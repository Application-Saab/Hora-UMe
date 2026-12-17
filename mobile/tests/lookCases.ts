import { BASE_LOOK, composeLook, type LookParams } from '../src/camera/look';

/** Test pixels: greys, saturated colours, and skin tones from very light to very deep. */
export const PIXELS: [number, number, number][] = [
  [0, 0, 0], [0.02, 0.02, 0.02], [0.18, 0.18, 0.18], [0.5, 0.5, 0.5], [0.8, 0.8, 0.8], [0.98, 0.98, 0.98], [1, 1, 1],
  [0.9, 0.1, 0.1], [0.1, 0.8, 0.2], [0.1, 0.2, 0.9], [0.95, 0.85, 0.1], [0.6, 0.2, 0.7], [0.2, 0.7, 0.75],
  // skin: light, medium, olive, brown, deep, and an orange-cast skin under tungsten
  [0.96, 0.8, 0.7], [0.87, 0.67, 0.53], [0.76, 0.6, 0.45], [0.55, 0.38, 0.27], [0.33, 0.21, 0.15], [0.9, 0.55, 0.3],
  // blue sky, green foliage, warm candle-lit wall, deep shadow, near-clipped highlight
  [0.45, 0.65, 0.92], [0.25, 0.42, 0.18], [0.7, 0.45, 0.2], [0.06, 0.05, 0.07], [1, 0.97, 0.9],
];

export const PARAM_SETS: { name: string; params: LookParams }[] = [
  { name: 'base', params: BASE_LOOK },
  { name: 'identity', params: { ...BASE_LOOK, contrast: 0, shadows: 0, highlights: 0, saturation: 1, vibrance: 0, skinHuePull: 0, warmth: 0 } },
  { name: 'backlit_warm', params: composeLook({ shadows: 0.2, highlights: 0.15, skinHuePull: 0.2, saturation: 0.97, exposureEV: 0.3 }) },
  { name: 'night', params: composeLook({ shadows: 0.08, contrast: -0.04, saturation: 0.94 }) },
  { name: 'galaxy_shade', params: composeLook({ saturation: 0.93, exposureEV: -0.1, skinHuePull: 0.2, warmth: 3, wb: [1.05, 1, 0.95] }) },
  { name: 'half_strength', params: { ...composeLook({ warmth: 4, tint: 2, contrast: 0.2 }), strength: 0.5 } },
];
