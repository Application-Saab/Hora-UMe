/**
 * Per-phone correction profiles.
 *
 * Every phone maker tunes its camera differently: some push saturation and
 * brightness, some lean cool, some flatten everything with heavy HDR. UMe
 * evens this out so the same party photographed on a Galaxy, a Pixel and an
 * iPhone looks like one consistent set.
 *
 * How a profile is chosen, most specific wins:
 *   1. a calibrated profile for this exact model, learned by the UMe server
 *      from photos people actually took with it (see GET /camera/profiles)
 *   2. a built-in profile for the maker / phone family
 *   3. a neutral default
 *
 * The built-in numbers are deliberately small starting points based on how
 * each maker's processing is widely known to render. They are NOT measured
 * calibrations. The server-learned layer is what makes them accurate over time.
 */
import type { StabilisationMode } from './capabilities';

export interface DeviceIdentity {
  manufacturer: string | null;
  brand: string | null;
  modelName: string | null;
  modelId: string | null;
  os: 'ios' | 'android' | 'web' | string;
  totalMemory: number | null; // bytes
  year: number | null;
}

/** Colour and tone offsets that feed the UMe look (all neutral at 0 / 1). */
export interface LookCorrection {
  /** White balance multipliers on linear R, G, B. */
  wb: [number, number, number];
  exposureEV: number;
  contrast: number;
  saturation: number; // multiplier
  vibrance: number;
  warmth: number;
  tint: number;
  shadows: number;
  highlights: number;
  skinHuePull: number;
}

export interface CaptureQuirks {
  /** Phone HDR ghosts or looks flat in dim light: turn it off below this light level. */
  hdrInLowLight: boolean;
  /** Use UMe's own multi-frame night merge (otherwise trust the phone's processing). */
  multiFrameNight: boolean;
  nightFrames: number;
  /** Longest side the on-device look is rendered at (memory safety on small phones). */
  maxLookSide: number;
  qualityPrioritization: 'speed' | 'balanced' | 'quality';
  preferredStabilisation: StabilisationMode | 'auto';
  /** Lock white balance while recording so colour doesn't drift mid-clip. */
  lockWhiteBalanceForVideo: boolean;
}

export interface CorrectionProfile {
  id: string;
  label: string;
  source: 'default' | 'builtin' | 'calibrated';
  look: LookCorrection;
  quirks: CaptureQuirks;
  /** How many photos the calibrated layer was learned from (0 when none). */
  samples: number;
  /** The calibration actually applied, reported back with each photo so the server can refine it. */
  calibration: { exposure_ev: number; warmth: number; tint: number; saturation: number };
}

/** Shape of one entry from the server's GET /camera/profiles. */
export interface RemoteCalibration {
  model_key: string;
  samples: number;
  exposure_ev: number;
  warmth: number;
  tint: number;
  saturation: number;
}

export const NEUTRAL_LOOK: LookCorrection = {
  wb: [1, 1, 1], exposureEV: 0, contrast: 0, saturation: 1, vibrance: 0, warmth: 0, tint: 0, shadows: 0, highlights: 0, skinHuePull: 0,
};

const DEFAULT_QUIRKS: CaptureQuirks = {
  hdrInLowLight: true,
  multiFrameNight: true,
  nightFrames: 5,
  maxLookSide: 4096,
  qualityPrioritization: 'quality',
  preferredStabilisation: 'auto',
  lockWhiteBalanceForVideo: true,
};

interface BuiltIn {
  id: string;
  label: string;
  match: RegExp;
  look?: Partial<LookCorrection>;
  quirks?: Partial<CaptureQuirks>;
  front?: Partial<LookCorrection>;
}

/** Ordered: the first match wins, so specific families come before makers. */
export const BUILTIN_PROFILES: BuiltIn[] = [
  {
    id: 'apple-iphone',
    label: 'iPhone',
    match: /\b(apple|iphone)\b/,
    // Smart HDR renders flat and bright; skin tends warm. iOS already fuses
    // several frames at 'quality', so UMe doesn't stack its own night merge.
    look: { contrast: 0.06, highlights: 0.05, warmth: -0.5 },
    quirks: { multiFrameNight: false },
    front: { warmth: -1 },
  },
  {
    id: 'google-pixel',
    label: 'Pixel',
    match: /\b(google|pixel)\b/,
    // Contrasty with cool, deep shadows.
    look: { contrast: -0.04, shadows: 0.08, warmth: 1.5 },
    quirks: { multiFrameNight: false }, // Night Sight-style fusion is applied by the phone in 'quality' mode
  },
  {
    id: 'samsung-galaxy-s',
    label: 'Galaxy S / Z',
    match: /\bsamsung\b.*\b(sm-[sfn]\d|galaxy (s|z|note))/,
    // Bright and saturated ("vivid") with strong blues.
    look: { saturation: 0.93, exposureEV: -0.1, skinHuePull: 0.2, highlights: 0.05 },
  },
  {
    id: 'samsung',
    label: 'Galaxy',
    match: /\bsamsung\b/,
    look: { saturation: 0.94, exposureEV: -0.1, skinHuePull: 0.2 },
    quirks: { hdrInLowLight: false },
  },
  {
    id: 'xiaomi',
    label: 'Xiaomi / Redmi / POCO',
    match: /\b(xiaomi|redmi|poco)\b/,
    // Warm and saturated, often with skin smoothing on the front camera.
    look: { saturation: 0.95, warmth: -1, skinHuePull: 0.15 },
    quirks: { hdrInLowLight: false },
  },
  {
    id: 'bbk',
    label: 'OnePlus / OPPO / vivo / realme',
    match: /\b(oneplus|oppo|vivo|realme|iqoo)\b/,
    look: { saturation: 0.95, tint: -0.5, skinHuePull: 0.15 },
    quirks: { hdrInLowLight: false },
  },
  {
    id: 'motorola',
    label: 'Motorola',
    match: /\b(motorola|moto)\b/,
    // Tends cool and flat.
    look: { warmth: 2, contrast: 0.06, saturation: 1.04 },
  },
  {
    id: 'android',
    label: 'Android',
    match: /./,
    look: {},
  },
];

export function modelKey(id: Pick<DeviceIdentity, 'manufacturer' | 'modelName' | 'modelId'>): string {
  const norm = (s: string | null) => (s ?? '').toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim();
  return `${norm(id.manufacturer) || 'unknown'}|${norm(id.modelId || id.modelName) || 'unknown'}`;
}

function addLook(base: LookCorrection, d: Partial<LookCorrection> | undefined): LookCorrection {
  if (!d) return base;
  return {
    wb: d.wb ? [base.wb[0] * d.wb[0], base.wb[1] * d.wb[1], base.wb[2] * d.wb[2]] : base.wb,
    exposureEV: base.exposureEV + (d.exposureEV ?? 0),
    contrast: base.contrast + (d.contrast ?? 0),
    saturation: base.saturation * (d.saturation ?? 1),
    vibrance: base.vibrance + (d.vibrance ?? 0),
    warmth: base.warmth + (d.warmth ?? 0),
    tint: base.tint + (d.tint ?? 0),
    shadows: base.shadows + (d.shadows ?? 0),
    highlights: base.highlights + (d.highlights ?? 0),
    skinHuePull: base.skinHuePull + (d.skinHuePull ?? 0),
  };
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Server calibrations are trusted gradually and always kept within safe bounds. */
export function calibrationLayer(c: RemoteCalibration): Partial<LookCorrection> {
  const trust = clamp((c.samples - 20) / 80, 0, 1); // 0 below 20 photos, full at 100
  return {
    exposureEV: clamp(c.exposure_ev, -0.5, 0.5) * trust,
    warmth: clamp(c.warmth, -4, 4) * trust,
    tint: clamp(c.tint, -3, 3) * trust,
    saturation: 1 + (clamp(c.saturation, 0.85, 1.15) - 1) * trust,
  };
}

export function resolveProfile(
  id: DeviceIdentity,
  position: 'back' | 'front' | 'external',
  remote: RemoteCalibration[] = [],
): CorrectionProfile {
  const hay = `${id.manufacturer ?? ''} ${id.brand ?? ''} ${id.modelName ?? ''} ${id.modelId ?? ''}`.toLowerCase();
  const isApple = id.os === 'ios';
  const builtin = isApple ? BUILTIN_PROFILES[0] : BUILTIN_PROFILES.find((p) => p.id !== 'apple-iphone' && p.match.test(hay)) ?? BUILTIN_PROFILES[BUILTIN_PROFILES.length - 1];

  let look = addLook(NEUTRAL_LOOK, builtin.look);
  if (position === 'front') look = addLook(look, builtin.front);
  const quirks: CaptureQuirks = { ...DEFAULT_QUIRKS, ...builtin.quirks };

  // Small-memory phones: render the look at a lower size and merge fewer night frames.
  const gb = id.totalMemory ? id.totalMemory / 1024 ** 3 : null;
  if (gb !== null && gb < 4) {
    quirks.maxLookSide = 3072;
    quirks.nightFrames = 3;
    quirks.qualityPrioritization = 'balanced';
  }

  const key = modelKey(id);
  const cal = remote.find((r) => r.model_key === key);
  let source: CorrectionProfile['source'] = builtin.id === 'android' ? 'default' : 'builtin';
  const applied = { exposure_ev: 0, warmth: 0, tint: 0, saturation: 1 };
  if (cal && cal.samples >= 20) {
    const layer = calibrationLayer(cal);
    look = addLook(look, layer);
    source = 'calibrated';
    Object.assign(applied, { exposure_ev: layer.exposureEV ?? 0, warmth: layer.warmth ?? 0, tint: layer.tint ?? 0, saturation: layer.saturation ?? 1 });
  }
  return {
    id: `${builtin.id}${position === 'front' ? '-front' : ''}${source === 'calibrated' ? '+cal' : ''}`,
    label: builtin.label,
    source,
    look,
    quirks,
    samples: cal?.samples ?? 0,
    calibration: applied,
  };
}
