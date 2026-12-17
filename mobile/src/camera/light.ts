/**
 * Light-aware shooting.
 *
 * Two live signals describe the light in front of the camera:
 *   - the camera's own auto-exposure readings (ISO, shutter time, aperture and
 *     white-balance gains), which give the absolute brightness of the scene
 *     (EV) and the colour of the light;
 *   - a small brightness histogram read from the live preview a few times a
 *     second, which shows backlight, harsh contrast and clipped highlights.
 *
 * From those, `analyseScene` names the situation ("dim indoor, warm light,
 * backlit") and `planShot` decides how to take the next photo: exposure bias,
 * HDR, low-light boost, how many frames to merge for a night shot, and the
 * scene adjustments for the UMe look. Everything here is pure TypeScript and
 * unit-tested; the hook in useLightMeter.ts feeds it real readings.
 */
import type { CameraCapabilities, StabilisationMode } from './capabilities';
import { NEUTRAL_LOOK, type CaptureQuirks, type CorrectionProfile, type LookCorrection } from './profiles';

export interface LumaStats {
  mean: number; // 0..1, display-encoded
  p05: number;
  p95: number;
  clippedHi: number; // share of samples at the top
  clippedLo: number; // share of samples at the bottom
  centre: number; // mean of the middle of the frame
  border: number; // mean of the outer ring
}

export interface MeterReading {
  iso: number; // 0 when the phone doesn't report it
  exposureDuration: number; // seconds, 0 when unknown
  aperture: number | null;
  temperatureK: number | null;
  wbGains: { redGain: number; greenGain: number; blueGain: number } | null;
  luma: LumaStats | null;
}

export type LightLevel = 'bright' | 'normal' | 'indoor' | 'dim' | 'dark' | 'night' | 'unknown';
export type LightSource = 'daylight' | 'shade' | 'warm' | 'fluorescent' | 'unknown';

export interface Scene {
  ev100: number | null;
  level: LightLevel;
  light: LightSource;
  temperatureK: number | null;
  backlit: boolean;
  highContrast: boolean;
}

export type AutoOnOff = 'auto' | 'on' | 'off';

export interface ShotOptions {
  hdr: AutoOnOff;
  night: 'auto' | 'off';
  flash: 'off' | 'on' | 'auto';
}

export interface ShotPlan {
  exposureBias: number;
  hdr: boolean;
  lowLightBoost: boolean;
  /** 0 = single shot; otherwise how many frames to capture for the night merge. */
  nightFrames: number;
  flashHint: boolean;
  /** Scene adjustments to the UMe look, added on top of the phone's profile. */
  look: Partial<LookCorrection>;
  /** Short label for the viewfinder, e.g. "Low light · Night 5". */
  label: string;
  reasons: string[];
}

const log2 = Math.log2;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));
const toLinear = (v: number) => Math.pow(clamp(v, 0.001, 1), 2.2);

/** Exposure value at ISO 100: how much light the scene has (higher = brighter). */
export function ev100(iso: number, seconds: number, aperture: number | null): number | null {
  if (!(iso > 0) || !(seconds > 0)) return null;
  const n = aperture && aperture > 0 ? aperture : 1.8;
  return log2((n * n) / seconds) - log2(iso / 100);
}

export function levelFor(ev: number | null): LightLevel {
  if (ev === null) return 'unknown';
  if (ev >= 12) return 'bright';
  if (ev >= 9) return 'normal';
  if (ev >= 6) return 'indoor';
  if (ev >= 3) return 'dim';
  if (ev >= 0) return 'dark';
  return 'night';
}

export function sourceFor(temperatureK: number | null, gains: MeterReading['wbGains']): LightSource {
  if (temperatureK && temperatureK > 0) {
    if (temperatureK < 3600) return 'warm';
    if (temperatureK < 4800) return 'fluorescent';
    if (temperatureK < 6300) return 'daylight';
    return 'shade';
  }
  if (gains && gains.redGain > 0 && gains.blueGain > 0) {
    // Under warm light the sensor sees lots of red, so the camera boosts blue.
    const r = gains.blueGain / gains.redGain;
    if (r > 1.35) return 'warm';
    if (r < 0.75) return 'shade';
    return 'daylight';
  }
  return 'unknown';
}

/**
 * iOS can convert a colour temperature into white-balance gains but not the
 * reverse, so search for the temperature whose gains best match the current ones.
 */
export function estimateTemperature(
  gains: { redGain: number; blueGain: number },
  convert: (t: { temperature: number; tint: number }) => { redGain: number; blueGain: number },
): number | null {
  if (!(gains.redGain > 0 && gains.blueGain > 0)) return null;
  const target = Math.log(gains.blueGain / gains.redGain);
  let best: number | null = null;
  let bestErr = Infinity;
  for (let t = 1800; t <= 12000; t += 200) {
    try {
      const g = convert({ temperature: t, tint: 0 });
      if (!(g.redGain > 0 && g.blueGain > 0)) continue;
      const err = Math.abs(Math.log(g.blueGain / g.redGain) - target);
      if (err < bestErr) {
        bestErr = err;
        best = t;
      }
    } catch {
      return null;
    }
  }
  return best;
}

export function analyseScene(r: MeterReading): Scene {
  let ev = ev100(r.iso, r.exposureDuration, r.aperture);
  // When auto-exposure runs out of range (very dark rooms) the preview stays dark.
  // Correct the estimate by how far the frame is from the mid-grey AE aims for.
  if (ev !== null && r.luma) ev += clamp(log2(toLinear(r.luma.mean) / 0.18), -3, 3);
  const l = r.luma;
  const backlit = !!l && ((l.border - l.centre > 0.2 && l.border > 0.5) || (l.clippedHi > 0.08 && l.centre < 0.35));
  const highContrast = !!l && (l.p95 - l.p05 > 0.85 || (l.clippedHi > 0.04 && l.clippedLo > 0.04));
  let level = levelFor(ev);
  if (level === 'unknown' && l) level = l.mean < 0.12 ? 'dark' : l.mean < 0.25 ? 'dim' : 'normal';
  return {
    ev100: ev === null ? null : Math.round(ev * 10) / 10,
    level,
    light: sourceFor(r.temperatureK, r.wbGains),
    temperatureK: r.temperatureK,
    backlit,
    highContrast,
  };
}

const LOW: LightLevel[] = ['dim', 'dark', 'night'];
const VERY_LOW: LightLevel[] = ['dark', 'night'];

/** Scene-specific tweaks to the UMe look. Small on purpose: the look should feel the same everywhere. */
export function sceneLook(s: Scene): Partial<LookCorrection> {
  const { wb: _wb, ...d } = NEUTRAL_LOOK;
  switch (s.light) {
    case 'warm':
      // Keep the cosy ambience, but stop skin going orange.
      d.skinHuePull += 0.2;
      d.saturation *= 0.97;
      break;
    case 'shade':
      d.warmth += 3; // counter the blue cast of shade and overcast skies
      break;
    case 'fluorescent':
      d.tint += 1; // counter the green of office lighting
      break;
  }
  if (s.level === 'dim') {
    d.shadows += 0.05;
    d.saturation *= 0.97;
  } else if (VERY_LOW.includes(s.level)) {
    d.shadows += 0.08;
    d.contrast -= 0.04;
    d.saturation *= 0.94; // colour noise shows up as blotchy saturation
  } else if (s.level === 'bright') {
    d.highlights += 0.1;
  }
  if (s.backlit) {
    d.shadows += 0.2;
    d.highlights += 0.15;
  } else if (s.highContrast) {
    d.shadows += 0.1;
    d.highlights += 0.15;
  }
  return d;
}

export function planShot(s: Scene, caps: Pick<CameraCapabilities, 'photoHDR' | 'lowLightBoost' | 'exposureBias' | 'flash'>, quirks: CaptureQuirks, opts: ShotOptions): ShotPlan {
  const reasons: string[] = [];
  const low = LOW.includes(s.level);
  const veryLow = VERY_LOW.includes(s.level);

  let hdr = false;
  if (caps.photoHDR) {
    if (opts.hdr === 'on') hdr = true;
    else if (opts.hdr === 'auto' && (s.backlit || s.highContrast) && !(low && !quirks.hdrInLowLight)) {
      hdr = true;
      reasons.push(s.backlit ? 'Backlit: HDR keeps faces and sky' : 'Strong contrast: HDR on');
    }
  }

  let bias = 0;
  if (s.backlit) {
    bias = hdr ? 0.3 : 0.7;
    reasons.push('Brightening the subject against bright light');
  } else if (s.highContrast && (s.level === 'bright' || s.level === 'normal')) {
    bias = -0.3;
    reasons.push('Protecting bright highlights');
  }
  const look = sceneLook(s);
  if (caps.exposureBias.supported) {
    bias = clamp(bias, caps.exposureBias.min, caps.exposureBias.max);
  } else if (bias !== 0) {
    // Phone can't bias exposure: do it afterwards in the look instead.
    look.exposureEV = (look.exposureEV ?? 0) + bias * 0.6;
    bias = 0;
  }

  const lowLightBoost = low && caps.lowLightBoost;
  if (lowLightBoost) reasons.push('Low light: phone low-light boost on');

  let nightFrames = 0;
  if (veryLow && quirks.multiFrameNight && opts.night === 'auto' && opts.flash !== 'on') {
    nightFrames = s.level === 'night' ? quirks.nightFrames : Math.max(3, quirks.nightFrames - 2);
    reasons.push(`Very low light: merging ${nightFrames} frames to cut noise`);
  }
  const flashHint = s.level === 'night' && nightFrames === 0 && caps.flash && opts.flash === 'off';

  const levelLabel: Record<LightLevel, string> = {
    bright: 'Bright', normal: 'Good light', indoor: 'Indoor', dim: 'Low light', dark: 'Dark', night: 'Very dark', unknown: 'Auto',
  };
  const parts = [levelLabel[s.level]];
  if (s.light === 'warm') parts.push('Warm light');
  if (s.backlit) parts.push('Backlit');
  if (hdr) parts.push('HDR');
  if (nightFrames) parts.push(`Night ${nightFrames}`);
  return { exposureBias: Math.round(bias * 10) / 10, hdr, lowLightBoost, nightFrames, flashHint, look, label: parts.join(' · '), reasons };
}

export interface VideoPlan {
  stabilisation: StabilisationMode | 'off';
  fps: 30 | 60;
  lowLightBoost: boolean;
  lockWhiteBalance: boolean;
  note: string | null;
}

export function planVideo(
  s: Scene,
  caps: Pick<CameraCapabilities, 'videoStabilisation' | 'fps60' | 'lowLightBoost' | 'whiteBalanceLock'>,
  profile: Pick<CorrectionProfile, 'quirks'>,
  wantFps: 30 | 60,
): VideoPlan {
  const pref = profile.quirks.preferredStabilisation;
  let stabilisation: VideoPlan['stabilisation'] = 'off';
  if (pref !== 'auto' && caps.videoStabilisation.includes(pref)) stabilisation = pref;
  else {
    // 'cinematic' is the sweet spot: strong smoothing without the extra crop and lag of the extended modes.
    stabilisation = (['cinematic', 'standard', 'cinematic-extended'] as StabilisationMode[]).find((m) => caps.videoStabilisation.includes(m)) ?? 'off';
  }
  const low = LOW.includes(s.level);
  let fps: 30 | 60 = wantFps === 60 && caps.fps60 ? 60 : 30;
  let note: string | null = null;
  if (fps === 60 && low) {
    fps = 30;
    note = '60 fps needs more light, recording at 30 fps';
  }
  return {
    stabilisation,
    fps,
    lowLightBoost: low && caps.lowLightBoost,
    lockWhiteBalance: caps.whiteBalanceLock && profile.quirks.lockWhiteBalanceForVideo,
    note,
  };
}

/**
 * Brightness statistics from the Y (luma) plane of a preview frame.
 * Samples a coarse grid so it costs well under a millisecond per frame.
 * Runs on the camera's frame thread, hence the 'worklet' directive.
 */
export function lumaStats(bytes: Uint8Array, width: number, height: number, bytesPerRow: number, videoRange: boolean): LumaStats {
  'worklet';
  const cols = 40;
  const rows = 30;
  const hist = new Array(32).fill(0);
  let sum = 0;
  let n = 0;
  let hi = 0;
  let lo = 0;
  let cSum = 0;
  let cN = 0;
  let bSum = 0;
  let bN = 0;
  for (let r = 0; r < rows; r++) {
    const y = Math.floor(((r + 0.5) * height) / rows);
    for (let c = 0; c < cols; c++) {
      const x = Math.floor(((c + 0.5) * width) / cols);
      let v = bytes[y * bytesPerRow + x] / 255;
      if (videoRange) v = (v * 255 - 16) / 219;
      v = v < 0 ? 0 : v > 1 ? 1 : v;
      sum += v;
      n++;
      hist[Math.min(31, Math.floor(v * 32))]++;
      if (v >= 0.97) hi++;
      if (v <= 0.03) lo++;
      const fx = (c + 0.5) / cols;
      const fy = (r + 0.5) / rows;
      if (fx > 0.3 && fx < 0.7 && fy > 0.3 && fy < 0.7) {
        cSum += v;
        cN++;
      } else if (fx < 0.15 || fx > 0.85 || fy < 0.15 || fy > 0.85) {
        bSum += v;
        bN++;
      }
    }
  }
  const pct = (p: number) => {
    let acc = 0;
    for (let i = 0; i < 32; i++) {
      acc += hist[i];
      if (acc >= p * n) return (i + 0.5) / 32;
    }
    return 1;
  };
  return {
    mean: sum / n,
    p05: pct(0.05),
    p95: pct(0.95),
    clippedHi: hi / n,
    clippedLo: lo / n,
    centre: cN ? cSum / cN : sum / n,
    border: bN ? bSum / bN : sum / n,
  };
}
