import assert from 'node:assert/strict';
import { test } from 'node:test';

import { capabilitiesOf, describe as describeCaps, type DeviceLike } from '../src/camera/capabilities';
import { analyseScene, estimateTemperature, ev100, lumaStats, planShot, planVideo, type MeterReading } from '../src/camera/light';
import { calibrationLayer, modelKey, resolveProfile, type DeviceIdentity } from '../src/camera/profiles';

function device(over: Partial<DeviceLike> = {}): DeviceLike {
  return {
    id: 'cam0', position: 'back', type: 'triple', manufacturer: 'Apple', modelID: 'x',
    physicalDevices: [{ type: 'ultra-wide-angle' }, { type: 'wide-angle' }, { type: 'telephoto' }],
    supportsPhotoHDR: true,
    supportedVideoDynamicRanges: [{ bitDepth: 'sdr-8-bit', colorSpace: 'srgb' }, { bitDepth: 'hdr-10-bit', colorSpace: 'hlg-bt2020' }],
    supportsFPS: (f) => f <= 60,
    supportsVideoStabilizationMode: (m) => ['standard', 'cinematic', 'cinematic-extended'].includes(m),
    getSupportedResolutions: (k) => (k === 'photo'
      ? [{ width: 4032, height: 3024 }, { width: 8064, height: 6048 }, { width: 1920, height: 1080 }]
      : [{ width: 3840, height: 2160 }, { width: 1920, height: 1080 }]),
    hasFlash: true, hasTorch: true, supportsLowLightBoost: false,
    supportsExposureBias: true, minExposureBias: -2, maxExposureBias: 2,
    supportsExposureLocking: true, supportsWhiteBalanceLocking: true,
    minZoom: 1, maxZoom: 30, zoomLensSwitchFactors: [2, 6], mediaTypes: ['video', 'depth'], lensAperture: 1.78,
    ...over,
  };
}

const iphone: DeviceIdentity = { manufacturer: 'Apple', brand: 'Apple', modelName: 'iPhone 16 Pro', modelId: 'iPhone17,1', os: 'ios', totalMemory: 8 * 1024 ** 3, year: 2024 };
const galaxy: DeviceIdentity = { manufacturer: 'samsung', brand: 'samsung', modelName: 'SM-S928B', modelId: null, os: 'android', totalMemory: 12 * 1024 ** 3, year: 2024 };
const budget: DeviceIdentity = { manufacturer: 'Xiaomi', brand: 'Redmi', modelName: 'Redmi 12C', modelId: null, os: 'android', totalMemory: 3 * 1024 ** 3, year: 2023 };

test('triple camera: lens buttons are relative to the main lens', () => {
  const c = capabilitiesOf(device());
  assert.deepEqual(c.zoom.stops.map((s) => s.label), ['0.5', '1', '3']);
  assert.equal(c.zoom.neutral, 2);
  assert.equal(c.depth, true);
  assert.equal(c.videoHDR, true);
  assert.deepEqual(c.videoStabilisation, ['cinematic-extended', 'cinematic', 'standard']);
  assert.deepEqual(c.photoResolutions.map((r) => r.key), ['standard', 'max']);
  assert.equal(c.photoResolutions[1].label, '49 MP');
  assert.deepEqual(c.videoResolutions.map((r) => r.key), ['1080p', '4k']);
  assert.ok(describeCaps(c).some((l) => l.includes('0.5x · 1x · 3x')));
});

test('single-lens budget phone: 1x and a 2x crop, no stabilisation, nothing crashes', () => {
  const c = capabilitiesOf(device({
    type: 'wide-angle', physicalDevices: [], zoomLensSwitchFactors: [], maxZoom: 8, supportsPhotoHDR: false,
    supportsVideoStabilizationMode: () => { throw new Error('not supported'); },
    getSupportedResolutions: (k) => (k === 'photo' ? [{ width: 4000, height: 3000 }] : [{ width: 1280, height: 720 }]),
    supportedVideoDynamicRanges: [], mediaTypes: ['video'], lensAperture: 0, hasFlash: false,
  }));
  assert.deepEqual(c.zoom.stops.map((s) => s.label), ['1', '2']);
  assert.deepEqual(c.videoStabilisation, []);
  assert.deepEqual(c.videoResolutions.map((r) => r.key), ['720p']);
  assert.equal(c.aperture, null);
  assert.equal(c.depth, false);
});

test('profiles: maker profiles, front camera layer, and low-memory phones', () => {
  assert.equal(resolveProfile(iphone, 'back').id, 'apple-iphone');
  assert.equal(resolveProfile(iphone, 'back').quirks.multiFrameNight, false);
  assert.equal(resolveProfile(iphone, 'front').id, 'apple-iphone-front');
  const g = resolveProfile(galaxy, 'back');
  assert.equal(g.id, 'samsung-galaxy-s');
  assert.ok(g.look.saturation < 1);
  const b = resolveProfile(budget, 'back');
  assert.equal(b.id, 'xiaomi');
  assert.equal(b.quirks.maxLookSide, 3072);
  assert.equal(b.quirks.nightFrames, 3);
  assert.equal(resolveProfile({ ...galaxy, manufacturer: 'Nokia', brand: 'Nokia', modelName: 'G42' }, 'back').source, 'default');
});

test('server calibration is trusted gradually and bounded', () => {
  const key = modelKey(galaxy);
  assert.equal(key, 'samsung|sm s928b');
  const few = resolveProfile(galaxy, 'back', [{ model_key: key, samples: 10, exposure_ev: 0.4, warmth: 3, tint: 0, saturation: 0.9 }]);
  assert.equal(few.source, 'builtin');
  const many = resolveProfile(galaxy, 'back', [{ model_key: key, samples: 500, exposure_ev: 5, warmth: 3, tint: 0, saturation: 0.9 }]);
  assert.equal(many.source, 'calibrated');
  assert.ok(Math.abs(many.look.exposureEV - (-0.1 + 0.5)) < 1e-9, 'exposure clamped to +0.5');
  assert.equal(calibrationLayer({ model_key: key, samples: 60, exposure_ev: 0.2, warmth: 2, tint: 0, saturation: 1 }).warmth, 1);
});

test('EV and light levels from real-world exposure readings', () => {
  // Sunny day: f/1.8, 1/4000 s, ISO 50 -> about EV 14
  assert.ok(Math.abs(ev100(50, 1 / 4000, 1.8)! - 14.6) < 0.1);
  // Living room: 1/60 s ISO 400 -> about EV 5.6
  const room: MeterReading = { iso: 400, exposureDuration: 1 / 60, aperture: 1.8, temperatureK: 3000, wbGains: null, luma: null };
  const s = analyseScene(room);
  assert.equal(s.level, 'dim');
  assert.equal(s.light, 'warm');
  assert.equal(ev100(0, 0.01, 1.8), null);
});

const flatLuma = (mean: number, extra: Partial<ReturnType<typeof lumaStats>> = {}) => ({ mean, p05: mean - 0.1, p95: mean + 0.1, clippedHi: 0, clippedLo: 0, centre: mean, border: mean, ...extra });

test('backlit scene: HDR and positive exposure bias', () => {
  const s = analyseScene({ iso: 50, exposureDuration: 1 / 2000, aperture: 1.8, temperatureK: 5600, wbGains: null, luma: flatLuma(0.5, { centre: 0.25, border: 0.8, clippedHi: 0.1, p05: 0.05, p95: 1 }) });
  assert.equal(s.backlit, true);
  const caps = capabilitiesOf(device());
  const p = planShot(s, caps, resolveProfile(iphone, 'back').quirks, { hdr: 'auto', night: 'auto', flash: 'off' });
  assert.equal(p.hdr, true);
  assert.equal(p.exposureBias, 0.3);
  assert.ok((p.look.shadows ?? 0) > 0.15);
  assert.match(p.label, /Backlit/);
  const off = planShot(s, caps, resolveProfile(iphone, 'back').quirks, { hdr: 'off', night: 'auto', flash: 'off' });
  assert.equal(off.hdr, false);
  assert.equal(off.exposureBias, 0.7);
});

test('very dark scene: night merge on Android, not on iPhone, never with flash on', () => {
  const s = analyseScene({ iso: 6400, exposureDuration: 1 / 8, aperture: 1.8, temperatureK: null, wbGains: { redGain: 1.2, greenGain: 1, blueGain: 2.4 }, luma: flatLuma(0.08) });
  assert.equal(s.level, 'night');
  assert.equal(s.light, 'warm');
  const caps = capabilitiesOf(device({ supportsLowLightBoost: true }));
  const android = planShot(s, caps, resolveProfile(galaxy, 'back').quirks, { hdr: 'auto', night: 'auto', flash: 'off' });
  assert.equal(android.nightFrames, 5);
  assert.equal(android.lowLightBoost, true);
  assert.equal(planShot(s, caps, resolveProfile(iphone, 'back').quirks, { hdr: 'auto', night: 'auto', flash: 'off' }).nightFrames, 0);
  assert.equal(planShot(s, caps, resolveProfile(galaxy, 'back').quirks, { hdr: 'auto', night: 'auto', flash: 'on' }).nightFrames, 0);
  assert.equal(planShot(s, caps, resolveProfile(budget, 'back').quirks, { hdr: 'auto', night: 'auto', flash: 'off' }).nightFrames, 3);
});

test('phones that cannot bias exposure get the brightening in the look instead', () => {
  const s = analyseScene({ iso: 50, exposureDuration: 1 / 2000, aperture: 1.8, temperatureK: null, wbGains: null, luma: flatLuma(0.5, { centre: 0.2, border: 0.8 }) });
  const caps = capabilitiesOf(device({ supportsExposureBias: false, supportsPhotoHDR: false }));
  const p = planShot(s, caps, resolveProfile(galaxy, 'back').quirks, { hdr: 'auto', night: 'auto', flash: 'off' });
  assert.equal(p.exposureBias, 0);
  assert.ok((p.look.exposureEV ?? 0) > 0.3);
});

test('video plan: cinematic stabilisation, 60 fps drops to 30 in low light, white balance lock', () => {
  const caps = capabilitiesOf(device());
  const bright = analyseScene({ iso: 50, exposureDuration: 1 / 1000, aperture: 1.8, temperatureK: 5600, wbGains: null, luma: null });
  const dim = analyseScene({ iso: 1600, exposureDuration: 1 / 30, aperture: 1.8, temperatureK: 3000, wbGains: null, luma: null });
  const prof = resolveProfile(iphone, 'back');
  assert.deepEqual(planVideo(bright, caps, prof, 60), { stabilisation: 'cinematic', fps: 60, lowLightBoost: false, lockWhiteBalance: true, note: null });
  const v = planVideo(dim, caps, prof, 60);
  assert.equal(v.fps, 30);
  assert.ok(v.note);
});

test('colour temperature search inverts the phone conversion', () => {
  // fake conversion: blue/red ratio grows as the light gets warmer
  const convert = ({ temperature }: { temperature: number; tint: number }) => ({ redGain: 1 + temperature / 10000, blueGain: 1 + 3000 / temperature });
  const g = convert({ temperature: 3200, tint: 0 });
  assert.equal(estimateTemperature(g, convert), 3200);
  assert.equal(estimateTemperature({ redGain: 0, blueGain: 1 }, convert), null);
});

test('preview luma statistics see a bright border around a dark subject', () => {
  const w = 160, h = 120, stride = 176;
  const buf = new Uint8Array(stride * h);
  for (let y = 0; y < h; y++) for (let x = 0; x < w; x++) {
    const centre = x > w * 0.3 && x < w * 0.7 && y > h * 0.3 && y < h * 0.7;
    buf[y * stride + x] = centre ? 50 : 250;
  }
  const s = lumaStats(buf, w, h, stride, false);
  assert.ok(s.border > 0.9 && s.centre < 0.25, JSON.stringify(s));
  assert.ok(s.clippedHi > 0.5);
  const v = lumaStats(new Uint8Array(stride * h).fill(16), w, h, stride, true);
  assert.equal(v.mean, 0);
});
