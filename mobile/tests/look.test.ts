import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { test } from 'node:test';

import CanvasKitInit from 'canvaskit-wasm';

import { BASE_LOOK, composeLook, LOOK_SKSL, LOOK_VERSION, lookPixel, lookUniforms } from '../src/camera/look';
import { PARAM_SETS, PIXELS } from './lookCases';

const vectors = JSON.parse(readFileSync(resolve(__dirname, '../../shared/ume_look_vectors.json'), 'utf8'));

test('reference look matches the shared vectors (same file the server tests against)', () => {
  assert.equal(vectors.version, LOOK_VERSION);
  assert.deepEqual(vectors.base, BASE_LOOK);
  for (const c of vectors.cases) {
    for (const px of c.pixels) {
      const got = lookPixel(px.in[0], px.in[1], px.in[2], c.params);
      got.forEach((v, i) => assert.ok(Math.abs(v - px.out[i]) < 1e-5, `${c.name} ${px.in} ch${i}: ${v} vs ${px.out[i]}`));
    }
  }
});

test('identity parameters leave pixels unchanged', () => {
  const id = PARAM_SETS.find((p) => p.name === 'identity')!.params;
  for (const [r, g, b] of PIXELS) {
    const out = lookPixel(r, g, b, id);
    [r, g, b].forEach((v, i) => assert.ok(Math.abs(out[i] - v) < 0.02, `${[r, g, b]} -> ${out}`));
  }
});

test('greys stay neutral apart from the intended warmth', () => {
  const p = { ...BASE_LOOK, warmth: 0 };
  for (const v of [0.1, 0.3, 0.5, 0.7, 0.9]) {
    const [r, g, b] = lookPixel(v, v, v, p);
    assert.ok(Math.abs(r - g) < 0.004 && Math.abs(g - b) < 0.004, `${v} -> ${r},${g},${b}`);
  }
});

test('skin tones keep their saturation while other colours get the boost', () => {
  const p = composeLook({ saturation: 1.2 });
  const chroma = ([r, g, b]: number[]) => Math.hypot(-0.168736 * r - 0.331264 * g + 0.5 * b, 0.5 * r - 0.418688 * g - 0.081312 * b);
  const skin = [0.87, 0.67, 0.53];
  const leaf = [0.25, 0.42, 0.18];
  const skinGain = chroma(lookPixel(skin[0], skin[1], skin[2], p)) / chroma(skin);
  const leafGain = chroma(lookPixel(leaf[0], leaf[1], leaf[2], p)) / chroma(leaf);
  assert.ok(skinGain < 1.1, `skin chroma gain ${skinGain}`);
  assert.ok(leafGain > 1.15, `foliage chroma gain ${leafGain}`);
});

test('orange-cast skin is pulled toward a natural hue', () => {
  const ang = ([r, g, b]: number[]) => Math.atan2(0.5 * r - 0.418688 * g - 0.081312 * b, -0.168736 * r - 0.331264 * g + 0.5 * b);
  const natural = Math.atan2(0.096, -0.072);
  const orange = [0.9, 0.55, 0.3];
  const out = lookPixel(orange[0], orange[1], orange[2], composeLook({ skinHuePull: 0.3 }));
  assert.ok(Math.abs(ang(out) - natural) < Math.abs(ang(orange) - natural));
});

test('highlights roll off instead of clipping when exposure is pushed', () => {
  const out = lookPixel(0.92, 0.9, 0.88, composeLook({ exposureEV: 1 }));
  assert.ok(out[2] < 0.99 && out[0] > out[2], `${out}`);
});

test('the GPU shader compiles and matches the reference within 8-bit rounding', async () => {
  const CK = await CanvasKitInit();
  const errors: string[] = [];
  const effect = CK.RuntimeEffect.Make(LOOK_SKSL, (e) => errors.push(e));
  assert.ok(effect, `SkSL failed to compile: ${errors.join('\n')}`);
  assert.equal(effect!.getUniformFloatCount(), lookUniforms(BASE_LOOK).length);

  const w = PIXELS.length;
  const bytes = new Uint8Array(w * 4);
  const q = PIXELS.map((px) => px.map((v) => Math.round(v * 255) / 255) as [number, number, number]);
  q.forEach((px, i) => {
    bytes.set([Math.round(px[0] * 255), Math.round(px[1] * 255), Math.round(px[2] * 255), 255], i * 4);
  });
  const info = { width: w, height: 1, alphaType: CK.AlphaType.Unpremul, colorType: CK.ColorType.RGBA_8888, colorSpace: CK.ColorSpace.SRGB };
  const img = CK.MakeImage(info, bytes, w * 4)!;
  for (const { name, params } of PARAM_SETS) {
    const surface = CK.MakeSurface(w, 1)!;
    const shader = effect!.makeShaderWithChildren(lookUniforms(params), [
      img.makeShaderOptions(CK.TileMode.Clamp, CK.TileMode.Clamp, CK.FilterMode.Nearest, CK.MipmapMode.None),
    ]);
    const paint = new CK.Paint();
    paint.setShader(shader);
    surface.getCanvas().drawRect(CK.XYWHRect(0, 0, w, 1), paint);
    const out = surface.makeImageSnapshot().readPixels(0, 0, info) as Uint8Array;
    q.forEach((px, i) => {
      const ref = lookPixel(px[0], px[1], px[2], params);
      for (let c = 0; c < 3; c++) {
        const diff = Math.abs(out[i * 4 + c] / 255 - ref[c]);
        assert.ok(diff <= 2.5 / 255, `${name} pixel ${px} ch${c}: gpu ${out[i * 4 + c]} vs ref ${(ref[c] * 255).toFixed(1)}`);
      }
    });
    surface.delete();
  }
});

test('skin detection covers light to deep skin and ignores sky and foliage', async () => {
  const { skinWeight } = await import('../src/camera/look');
  const w = ([r, g, b]: number[]) => {
    const yy = 0.299 * r + 0.587 * g + 0.114 * b;
    const cb = -0.168736 * r - 0.331264 * g + 0.5 * b;
    const cr = 0.5 * r - 0.418688 * g - 0.081312 * b;
    return skinWeight(cb, cr, yy, Math.hypot(cb, cr), 1).skin;
  };
  for (const s of [[0.96, 0.8, 0.7], [0.87, 0.67, 0.53], [0.76, 0.6, 0.45], [0.55, 0.38, 0.27], [0.33, 0.21, 0.15]]) {
    assert.ok(w(s) > 0.5, `skin ${s}: ${w(s)}`);
  }
  for (const n of [[0.45, 0.65, 0.92], [0.25, 0.42, 0.18], [0.5, 0.5, 0.5], [0.1, 0.2, 0.9]]) assert.equal(w(n), 0, `not skin ${n}`);
});
