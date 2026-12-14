/**
 * What this phone's camera can actually do.
 *
 * VisionCamera exposes a lot of per-device detail. This module boils it down to
 * the handful of facts the UMe camera needs (and that the UI shows), so the rest
 * of the app never has to guess. It is pure TypeScript with no native imports,
 * so it is unit-tested with fake devices.
 */

export type Position = 'back' | 'front' | 'external';

/** The subset of VisionCamera's `CameraDevice` that UMe reads. */
export interface DeviceLike {
  id: string;
  position: Position | string;
  type: string;
  manufacturer?: string;
  modelID?: string;
  physicalDevices: { type: string }[];
  isVirtualDevice?: boolean;
  supportsPhotoHDR: boolean;
  supportedVideoDynamicRanges: { bitDepth: string; colorSpace: string }[];
  supportsFPS(fps: number): boolean;
  supportsVideoStabilizationMode(mode: string): boolean;
  getSupportedResolutions(kind: 'photo' | 'video' | 'stream' | string): { width: number; height: number }[];
  hasFlash: boolean;
  hasTorch: boolean;
  supportsLowLightBoost: boolean;
  supportsExposureBias: boolean;
  minExposureBias: number;
  maxExposureBias: number;
  supportsExposureLocking?: boolean;
  supportsWhiteBalanceLocking: boolean;
  supportsFocusMetering?: boolean;
  minZoom: number;
  maxZoom: number;
  zoomLensSwitchFactors: number[];
  mediaTypes: string[];
  lensAperture: number;
  focalLength?: number;
}

export type StabilisationMode = 'off' | 'standard' | 'cinematic' | 'cinematic-extended' | 'cinematic-extended-enhanced';

export interface ZoomStop {
  /** Label shown on the lens button, e.g. "0.5", "1", "3". */
  label: string;
  /** Value to pass to the camera's zoom. */
  zoom: number;
}

export interface ResolutionOption {
  key: string;
  label: string;
  width: number;
  height: number;
  megapixels: number;
}

export interface CameraCapabilities {
  deviceId: string;
  position: Position;
  lenses: string[];
  zoom: { min: number; max: number; neutral: number; stops: ZoomStop[] };
  flash: boolean;
  torch: boolean;
  photoHDR: boolean;
  videoHDR: boolean;
  lowLightBoost: boolean;
  exposureBias: { supported: boolean; min: number; max: number };
  exposureLock: boolean;
  whiteBalanceLock: boolean;
  tapToFocus: boolean;
  /** Real depth capture (dual/TrueDepth/LiDAR). Otherwise UMe portrait uses person segmentation. */
  depth: boolean;
  fps60: boolean;
  /** Best stabilisation mode available for video, strongest first. */
  videoStabilisation: StabilisationMode[];
  photoResolutions: ResolutionOption[];
  videoResolutions: ResolutionOption[];
  aperture: number | null;
}

const STAB_ORDER: StabilisationMode[] = ['cinematic-extended-enhanced', 'cinematic-extended', 'cinematic', 'standard'];

function mp(w: number, h: number) {
  return Math.round((w * h) / 100_000) / 10;
}

/** Sizes are reported in sensor orientation on some phones and portrait on others. */
function longShort(s: { width: number; height: number }) {
  return { long: Math.max(s.width, s.height), short: Math.min(s.width, s.height) };
}

/** Pick a few useful photo sizes: the largest 4:3 and a 12 MP-class 4:3 if the sensor is bigger. */
export function photoOptions(sizes: { width: number; height: number }[]): ResolutionOption[] {
  const four3 = sizes
    .map(longShort)
    .filter((s) => Math.abs(s.long / s.short - 4 / 3) < 0.02)
    .sort((a, b) => b.long * b.short - a.long * a.short);
  if (!four3.length) return [];
  const out: ResolutionOption[] = [];
  const max = four3[0];
  const twelve = four3.find((s) => s.long * s.short <= 13_000_000);
  if (twelve && twelve !== max) {
    out.push({ key: 'standard', label: `${Math.round(mp(twelve.long, twelve.short))} MP`, width: twelve.short, height: twelve.long, megapixels: mp(twelve.long, twelve.short) });
  }
  out.push({ key: 'max', label: `${Math.round(mp(max.long, max.short))} MP`, width: max.short, height: max.long, megapixels: mp(max.long, max.short) });
  return out;
}

export function videoOptions(sizes: { width: number; height: number }[]): ResolutionOption[] {
  const has = (long: number, short: number) => sizes.some((s) => { const l = longShort(s); return l.long >= long && l.short >= short; });
  const out: ResolutionOption[] = [];
  if (has(1920, 1080)) out.push({ key: '1080p', label: '1080p', width: 1080, height: 1920, megapixels: mp(1920, 1080) });
  if (has(3840, 2160)) out.push({ key: '4k', label: '4K', width: 2160, height: 3840, megapixels: mp(3840, 2160) });
  if (!out.length) out.push({ key: '720p', label: '720p', width: 720, height: 1280, megapixels: mp(1280, 720) });
  return out;
}

/**
 * Lens buttons. On multi-lens "virtual" cameras, zoom 1.0 is the widest lens
 * (often the 0.5x ultra-wide), and the 1x main lens sits at the first switch
 * factor. Labels are therefore relative to the main lens, like the phone's own camera app.
 */
export function zoomStops(d: Pick<DeviceLike, 'minZoom' | 'maxZoom' | 'zoomLensSwitchFactors' | 'physicalDevices'>): { neutral: number; stops: ZoomStop[] } {
  const hasUltraWide = d.physicalDevices.some((p) => p.type === 'ultra-wide-angle');
  const switches = [...d.zoomLensSwitchFactors].filter((z) => z > d.minZoom && z <= d.maxZoom).sort((a, b) => a - b);
  const neutral = hasUltraWide && switches.length ? switches[0] : Math.max(1, d.minZoom);
  const fmt = (v: number) => (Math.abs(v - Math.round(v)) < 0.05 ? String(Math.round(v)) : v.toFixed(1).replace(/\.0$/, ''));
  const stops: ZoomStop[] = [];
  const add = (zoom: number) => {
    const label = fmt(zoom / neutral);
    if (!stops.some((s) => s.label === label)) stops.push({ label, zoom });
  };
  if (hasUltraWide && neutral > d.minZoom) add(d.minZoom);
  add(neutral);
  for (const z of switches) if (z > neutral) add(z);
  // A 2x crop is handy on phones without a telephoto lens.
  if (stops.length < 3 && d.maxZoom >= neutral * 2) add(neutral * 2);
  return { neutral, stops };
}

export function stabilisationModes(d: Pick<DeviceLike, 'supportsVideoStabilizationMode'>): StabilisationMode[] {
  const out: StabilisationMode[] = [];
  for (const m of STAB_ORDER) {
    try {
      if (d.supportsVideoStabilizationMode(m)) out.push(m);
    } catch {
      /* mode unknown on this platform */
    }
  }
  return out;
}

export function capabilitiesOf(d: DeviceLike): CameraCapabilities {
  const safe = <T,>(fn: () => T, fallback: T): T => {
    try {
      return fn();
    } catch {
      return fallback;
    }
  };
  const { neutral, stops } = zoomStops(d);
  const lenses = d.physicalDevices.length ? d.physicalDevices.map((p) => p.type) : [d.type];
  return {
    deviceId: d.id,
    position: (['back', 'front', 'external'].includes(d.position) ? d.position : 'back') as Position,
    lenses,
    zoom: { min: d.minZoom, max: d.maxZoom, neutral, stops },
    flash: d.hasFlash,
    torch: d.hasTorch,
    photoHDR: d.supportsPhotoHDR,
    videoHDR: d.supportedVideoDynamicRanges.some((r) => r.bitDepth === 'hdr-10-bit'),
    lowLightBoost: d.supportsLowLightBoost,
    exposureBias: { supported: d.supportsExposureBias, min: d.minExposureBias, max: d.maxExposureBias },
    exposureLock: !!d.supportsExposureLocking,
    whiteBalanceLock: d.supportsWhiteBalanceLocking,
    tapToFocus: d.supportsFocusMetering !== false,
    depth: d.mediaTypes.includes('depth'),
    fps60: safe(() => d.supportsFPS(60), false),
    videoStabilisation: safe(() => stabilisationModes(d), []),
    photoResolutions: photoOptions(safe(() => d.getSupportedResolutions('photo'), [])),
    videoResolutions: videoOptions(safe(() => d.getSupportedResolutions('video'), [])),
    aperture: d.lensAperture > 0 ? d.lensAperture : null,
  };
}

/** Plain-language list for the "What this phone can do" sheet. */
export function describe(c: CameraCapabilities): string[] {
  const out: string[] = [];
  const lensNames: Record<string, string> = { 'ultra-wide-angle': 'ultra-wide', 'wide-angle': 'main', telephoto: 'telephoto' };
  const lenses = c.lenses.map((l) => lensNames[l]).filter(Boolean);
  if (lenses.length) out.push(`Lenses: ${lenses.join(', ')}`);
  out.push(`Zoom: ${c.zoom.stops.map((s) => `${s.label}x`).join(' · ')} (up to ${Math.round(c.zoom.max / c.zoom.neutral)}x)`);
  if (c.photoResolutions.length) out.push(`Photos up to ${c.photoResolutions[c.photoResolutions.length - 1].label}`);
  out.push(`Video up to ${c.videoResolutions[c.videoResolutions.length - 1].label}${c.fps60 ? ', 60 fps' : ''}`);
  out.push(c.photoHDR ? 'Photo HDR: yes' : 'Photo HDR: no');
  out.push(c.videoStabilisation.length ? `Video stabilisation: ${c.videoStabilisation[0].replace(/-/g, ' ')}` : 'Video stabilisation: none (UMe stabilises on the server)');
  out.push(c.lowLightBoost ? 'Low-light boost: yes' : 'Low-light boost: no (UMe uses multi-frame night shots)');
  out.push(c.depth ? 'Portrait: depth camera' : 'Portrait: UMe person detection');
  out.push(c.flash ? 'Flash: yes' : c.position === 'front' ? 'Flash: screen flash (front camera)' : 'Flash: no');
  return out;
}
