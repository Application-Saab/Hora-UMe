/**
 * Applies the UMe look to a captured photo on the phone's GPU (Skia).
 *
 * photo -> upright image (VisionCamera applies the orientation) -> raw pixels
 *       -> Skia image -> LOOK_SKSL shader on an offscreen GPU surface
 *       -> pixels -> JPEG file
 *
 * If anything fails (an unusual pixel format, out of memory on a small phone),
 * the untouched photo is kept and marked so the server applies the same look.
 */
import { AlphaType, ColorType, FilterMode, MipmapMode, Skia, TileMode, type SkImage, type SkRuntimeEffect } from '@shopify/react-native-skia';
import { Images, type Image as NitroImage } from 'react-native-nitro-image';
import type { Photo } from 'react-native-vision-camera';

import { LOOK_SKSL, lookUniforms, type LookParams } from './look';

let effect: SkRuntimeEffect | null | undefined;

function lookEffect(): SkRuntimeEffect {
  if (effect === undefined) effect = Skia.RuntimeEffect.Make(LOOK_SKSL);
  if (!effect) throw new Error('UMe look shader failed to compile on this device');
  return effect;
}

export interface RenderedPhoto {
  uri: string;
  width: number;
  height: number;
  lookApplied: boolean;
  error?: string;
  ms: number;
}

const fileUri = (p: string) => (p.startsWith('file://') ? p : `file://${p}`);

async function toSkImage(img: NitroImage): Promise<SkImage> {
  const raw = await img.toRawPixelDataAsync(false);
  const colorType =
    raw.pixelFormat === 'RGBA' || raw.pixelFormat === 'RGBX' ? ColorType.RGBA_8888
      : raw.pixelFormat === 'BGRA' || raw.pixelFormat === 'BGRX' ? ColorType.BGRA_8888
        : null;
  if (colorType !== null) {
    const bytesPerRow = Math.round(raw.buffer.byteLength / raw.height);
    const sk = Skia.Image.MakeImage(
      { width: raw.width, height: raw.height, colorType, alphaType: AlphaType.Opaque },
      Skia.Data.fromBytes(new Uint8Array(raw.buffer)),
      bytesPerRow,
    );
    if (sk) return sk;
  }
  // Unusual layout: go through an encoded copy (already upright, so no EXIF rotation involved).
  const enc = await img.toEncodedImageDataAsync('jpg', 1);
  const sk = Skia.Image.MakeImageFromEncoded(Skia.Data.fromBytes(new Uint8Array(enc.buffer)));
  if (!sk) throw new Error('could not decode photo');
  return sk;
}

export async function renderLook(photo: Photo, params: LookParams, maxSide: number, quality = 0.95): Promise<RenderedPhoto> {
  const t0 = Date.now();
  let img = await photo.toImageAsync();
  const long = Math.max(img.width, img.height);
  if (long > maxSide) {
    const s = maxSide / long;
    img = await img.resizeAsync(Math.round(img.width * s), Math.round(img.height * s));
  }
  try {
    const src = await toSkImage(img);
    const w = src.width();
    const h = src.height();
    const surface = Skia.Surface.MakeOffscreen(w, h) ?? Skia.Surface.Make(w, h);
    if (!surface) throw new Error('no GPU surface');
    const paint = Skia.Paint();
    paint.setShader(
      lookEffect().makeShaderWithChildren(lookUniforms(params), [
        src.makeShaderOptions(TileMode.Clamp, TileMode.Clamp, FilterMode.Nearest, MipmapMode.None),
      ]),
    );
    surface.getCanvas().drawRect(Skia.XYWHRect(0, 0, w, h), paint);
    surface.flush();
    const pixels = surface.makeImageSnapshot().readPixels(0, 0, { width: w, height: h, colorType: ColorType.RGBA_8888, alphaType: AlphaType.Unpremul });
    if (!pixels || !(pixels instanceof Uint8Array)) throw new Error('could not read back pixels');
    const out = await Images.loadFromRawPixelDataAsync({ buffer: pixels.buffer as ArrayBuffer, width: w, height: h, pixelFormat: 'RGBA' });
    const path = await out.saveToTemporaryFileAsync('jpg', quality);
    return { uri: fileUri(path), width: w, height: h, lookApplied: true, ms: Date.now() - t0 };
  } catch (e) {
    const path = await img.saveToTemporaryFileAsync('jpg', quality);
    return { uri: fileUri(path), width: img.width, height: img.height, lookApplied: false, error: (e as Error).message, ms: Date.now() - t0 };
  }
}

/** Night-burst frames are uploaded without the look: the server merges them, then applies it. */
export async function savePlain(photo: Photo, maxSide: number, quality = 0.95): Promise<string> {
  let img = await photo.toImageAsync();
  const long = Math.max(img.width, img.height);
  if (long > maxSide) {
    const s = maxSide / long;
    img = await img.resizeAsync(Math.round(img.width * s), Math.round(img.height * s));
  }
  return fileUri(await img.saveToTemporaryFileAsync('jpg', quality));
}
