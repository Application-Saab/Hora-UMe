/**
 * The UMe look: one colour and tone signature for every photo and video,
 * whichever phone took it.
 *
 * The same maths exists in three places and is kept identical by shared test
 * vectors (shared/ume_look_vectors.json):
 *   - `lookPixel` below: the reference implementation (TypeScript, tested)
 *   - `LOOK_SKSL`: the GPU shader the phone runs on each captured photo (Skia)
 *   - backend/app/pipeline/look.py: the server version, used for video frames,
 *     night merges and any photo the phone couldn't process
 *
 * Steps, per pixel:
 *   1. white balance + exposure in linear light (per-phone and per-scene correction)
 *   2. tone curve on brightness only (contrast, lifted shadows, protected highlights),
 *      so colours keep their hue as brightness changes
 *   3. saturation and vibrance, with skin tones held near natural saturation
 *   4. skin hue gently pulled toward the natural "skin tone line" (works for every
 *      skin tone, because it acts on hue, not on how light or dark the skin is)
 *   5. a touch of warmth, lighter on skin
 */
import { NEUTRAL_LOOK, type LookCorrection } from './profiles';

export const LOOK_VERSION = 'ume-look-1';

export interface LookParams {
  wb: [number, number, number];
  exposureEV: number;
  contrast: number;
  shadows: number;
  highlights: number;
  saturation: number;
  vibrance: number;
  skinProtect: number;
  skinHuePull: number;
  warmth: number;
  tint: number;
  strength: number;
}

/** The base UMe look before any phone or scene correction. */
export const BASE_LOOK: LookParams = {
  wb: [1, 1, 1],
  exposureEV: 0,
  contrast: 0.12,
  shadows: 0.06,
  highlights: 0.08,
  saturation: 1.05,
  vibrance: 0.15,
  skinProtect: 1,
  skinHuePull: 0.1,
  warmth: 1,
  tint: 0,
  strength: 1,
};

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Base look + phone profile + scene adjustments, clamped to safe ranges. */
export function composeLook(...layers: (Partial<LookCorrection> | undefined)[]): LookParams {
  const p: LookParams = { ...BASE_LOOK, wb: [...BASE_LOOK.wb] as [number, number, number] };
  for (const l of layers) {
    if (!l) continue;
    if (l.wb) p.wb = [p.wb[0] * l.wb[0], p.wb[1] * l.wb[1], p.wb[2] * l.wb[2]];
    p.exposureEV += l.exposureEV ?? 0;
    p.contrast += l.contrast ?? 0;
    p.shadows += l.shadows ?? 0;
    p.highlights += l.highlights ?? 0;
    p.saturation *= l.saturation ?? 1;
    p.vibrance += l.vibrance ?? 0;
    p.skinHuePull += l.skinHuePull ?? 0;
    p.warmth += l.warmth ?? 0;
    p.tint += l.tint ?? 0;
  }
  p.wb = p.wb.map((v) => clamp(v, 0.7, 1.4)) as [number, number, number];
  p.exposureEV = clamp(p.exposureEV, -1, 1);
  p.contrast = clamp(p.contrast, -0.2, 0.4);
  p.shadows = clamp(p.shadows, 0, 0.4);
  p.highlights = clamp(p.highlights, 0, 0.4);
  p.saturation = clamp(p.saturation, 0.7, 1.3);
  p.vibrance = clamp(p.vibrance, 0, 0.5);
  p.skinHuePull = clamp(p.skinHuePull, 0, 0.5);
  p.warmth = clamp(p.warmth, -8, 8);
  p.tint = clamp(p.tint, -6, 6);
  return p;
}

export { NEUTRAL_LOOK };

/** Order of the shader's float uniforms. */
export function lookUniforms(p: LookParams): number[] {
  return [
    p.wb[0], p.wb[1], p.wb[2],
    p.exposureEV, p.contrast, p.shadows, p.highlights,
    p.saturation, p.vibrance, p.skinProtect, p.skinHuePull,
    p.warmth, p.tint, p.strength,
  ];
}

// ---------------------------------------------------------------- reference implementation
const SKIN_CB = -0.072;
const SKIN_CR = 0.096;
const SKIN_ANGLE = Math.atan2(SKIN_CR, SKIN_CB);

export function toLinear(c: number): number {
  return c <= 0.04045 ? c / 12.92 : Math.pow((c + 0.055) / 1.055, 2.4);
}
export function toSrgb(l: number): number {
  return l <= 0.0031308 ? l * 12.92 : 1.055 * Math.pow(l, 1 / 2.4) - 0.055;
}
const smoothstep = (a: number, b: number, x: number) => {
  const t = clamp((x - a) / (b - a), 0, 1);
  return t * t * (3 - 2 * t);
};
const mix = (a: number, b: number, t: number) => a + (b - a) * t;

/**
 * Highlight shoulder: only when exposure/white balance push brightness past 1.
 * Maps [0.8, maxY] smoothly onto [0.8, 1] (Reinhard curve); identity otherwise.
 */
function shoulder(Y: number, maxY: number): number {
  const k = 0.8;
  const X = maxY - k;
  const R = 1 - k;
  if (Y <= k || X <= R) return Y;
  const L = (X * R) / (X - R);
  const x = Y - k;
  return k + x / (1 + x / L);
}

/** Skin weight from hue angle and chroma in the CbCr plane (0 = not skin, 1 = skin). */
export function skinWeight(cb: number, cr: number, yy: number, chroma: number, protect: number): { skin: number; dAng: number } {
  if (chroma <= 0.01) return { skin: 0, dAng: 0 };
  let dAng = SKIN_ANGLE - Math.atan2(cr, cb);
  if (dAng > Math.PI) dAng -= 2 * Math.PI;
  if (dAng < -Math.PI) dAng += 2 * Math.PI;
  const hueW = clamp(1 - (Math.abs(dAng) - 0.3) / 0.2, 0, 1);
  const chromaW = smoothstep(0.02, 0.05, chroma) * (1 - smoothstep(0.25, 0.35, chroma));
  return { skin: hueW * chromaW * smoothstep(0.08, 0.2, yy) * protect, dAng };
}

/** Apply the look to one sRGB pixel (channels 0..1). */
export function lookPixel(r0: number, g0: number, b0: number, p: LookParams): [number, number, number] {
  const gain = Math.pow(2, p.exposureEV);
  let r = toLinear(r0) * p.wb[0] * gain;
  let g = toLinear(g0) * p.wb[1] * gain;
  let b = toLinear(b0) * p.wb[2] * gain;

  // 2. tone curve on luminance
  const Y = 0.2126 * r + 0.7152 * g + 0.0722 * b;
  const Yc = shoulder(Y, gain * Math.max(p.wb[0], p.wb[1], p.wb[2]));
  let y = toSrgb(Yc);
  y = y + p.contrast * (y - 0.5) * (1 - Math.abs(2 * y - 1));
  y = y + p.shadows * 4 * y * Math.pow(1 - y, 3);
  y = y - p.highlights * 4 * Math.pow(y, 3) * (1 - y);
  y = clamp(y, 0, 1);
  const Yt = toLinear(y);
  const ratio = Yt / Math.max(Y, 1e-5);
  r *= ratio;
  g *= ratio;
  b *= ratio;
  const m = Math.max(r, g, b);
  if (m > 1) {
    const t = clamp((m - 1) / Math.max(m - Yt, 1e-5), 0, 1);
    r = mix(r, Yt, t);
    g = mix(g, Yt, t);
    b = mix(b, Yt, t);
  }
  const er = toSrgb(clamp(r, 0, 1));
  const eg = toSrgb(clamp(g, 0, 1));
  const eb = toSrgb(clamp(b, 0, 1));

  // 3-5. colour, in YCbCr
  const yy = 0.299 * er + 0.587 * eg + 0.114 * eb;
  let cb = -0.168736 * er - 0.331264 * eg + 0.5 * eb;
  let cr = 0.5 * er - 0.418688 * eg - 0.081312 * eb;
  const chroma = Math.sqrt(cb * cb + cr * cr);
  const { skin, dAng } = skinWeight(cb, cr, yy, chroma, p.skinProtect);
  const sat = p.saturation * (1 + p.vibrance * clamp(1 - chroma / 0.16, 0, 1));
  const s = mix(sat, clamp(sat, 0.97, 1.03), skin);
  const rot = dAng * p.skinHuePull * skin;
  const cs = Math.cos(rot);
  const sn = Math.sin(rot);
  const cbr = cb * cs - cr * sn;
  const crr = cb * sn + cr * cs;
  cb = cbr * s;
  cr = crr * s;
  const wf = 1 - 0.5 * skin;
  cb += -p.warmth * 0.006 * wf;
  cr += (p.warmth * 0.003 + p.tint * 0.004) * wf;
  const outR = clamp(yy + 1.402 * cr, 0, 1);
  const outG = clamp(yy - 0.344136 * cb - 0.714136 * cr, 0, 1);
  const outB = clamp(yy + 1.772 * cb, 0, 1);
  return [mix(r0, outR, p.strength), mix(g0, outG, p.strength), mix(b0, outB, p.strength)];
}

// ---------------------------------------------------------------- GPU shader (Skia SkSL)
export const LOOK_SKSL = `
uniform shader image;
uniform float3 wb;
uniform float exposureEV;
uniform float contrast;
uniform float shadows;
uniform float highlights;
uniform float saturation;
uniform float vibrance;
uniform float skinProtect;
uniform float skinHuePull;
uniform float warmth;
uniform float tint;
uniform float strength;

float toLin(float c) { return c <= 0.04045 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4); }
float toSrgb(float l) { return l <= 0.0031308 ? l * 12.92 : 1.055 * pow(l, 1.0 / 2.4) - 0.055; }

half4 main(float2 xy) {
  half4 src = image.eval(xy);
  float3 c0 = clamp(float3(src.rgb), 0.0, 1.0);
  float gain = exp2(exposureEV);
  float3 lin = float3(toLin(c0.r), toLin(c0.g), toLin(c0.b)) * wb * gain;

  float Y = dot(lin, float3(0.2126, 0.7152, 0.0722));
  float Yc = Y;
  float X = gain * max(wb.r, max(wb.g, wb.b)) - 0.8;
  if (Y > 0.8 && X > 0.2) {
    float L = X * 0.2 / (X - 0.2);
    float x = Y - 0.8;
    Yc = 0.8 + x / (1.0 + x / L);
  }
  float y = toSrgb(Yc);
  y = y + contrast * (y - 0.5) * (1.0 - abs(2.0 * y - 1.0));
  y = y + shadows * 4.0 * y * pow(1.0 - y, 3.0);
  y = y - highlights * 4.0 * pow(y, 3.0) * (1.0 - y);
  y = clamp(y, 0.0, 1.0);
  float Yt = toLin(y);
  lin *= Yt / max(Y, 0.00001);
  float m = max(lin.r, max(lin.g, lin.b));
  if (m > 1.0) {
    float t = clamp((m - 1.0) / max(m - Yt, 0.00001), 0.0, 1.0);
    lin = mix(lin, float3(Yt), t);
  }
  lin = clamp(lin, 0.0, 1.0);
  float3 e = float3(toSrgb(lin.r), toSrgb(lin.g), toSrgb(lin.b));

  float yy = dot(e, float3(0.299, 0.587, 0.114));
  float cb = dot(e, float3(-0.168736, -0.331264, 0.5));
  float cr = dot(e, float3(0.5, -0.418688, -0.081312));
  float chroma = sqrt(cb * cb + cr * cr);
  float skin = 0.0;
  float dAng = 0.0;
  if (chroma > 0.01) {
    dAng = atan(0.096, -0.072) - atan(cr, cb);
    if (dAng > 3.14159265) { dAng -= 6.2831853; }
    if (dAng < -3.14159265) { dAng += 6.2831853; }
    float hueW = clamp(1.0 - (abs(dAng) - 0.3) / 0.2, 0.0, 1.0);
    float chromaW = smoothstep(0.02, 0.05, chroma) * (1.0 - smoothstep(0.25, 0.35, chroma));
    skin = hueW * chromaW * smoothstep(0.08, 0.2, yy) * skinProtect;
  }
  float sat = saturation * (1.0 + vibrance * clamp(1.0 - chroma / 0.16, 0.0, 1.0));
  float s = mix(sat, clamp(sat, 0.97, 1.03), skin);
  float rot = dAng * skinHuePull * skin;
  float cs = cos(rot);
  float sn = sin(rot);
  float cbr = cb * cs - cr * sn;
  float crr = cb * sn + cr * cs;
  cb = cbr * s;
  cr = crr * s;
  float wf = 1.0 - 0.5 * skin;
  cb += -warmth * 0.006 * wf;
  cr += (warmth * 0.003 + tint * 0.004) * wf;
  float3 outc = clamp(float3(yy + 1.402 * cr, yy - 0.344136 * cb - 0.714136 * cr, yy + 1.772 * cb), 0.0, 1.0);
  return half4(half3(mix(c0, outc, strength)), 1.0);
}
`;
