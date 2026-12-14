/**
 * Live light meter for the viewfinder.
 *
 * - A small YUV frame stream (640x480) is sampled on the camera thread for a
 *   brightness histogram (backlight, harsh contrast, clipping).
 * - Twice a second the camera's own ISO / shutter / white-balance readings are
 *   combined with it into a Scene (see light.ts).
 * - The Scene only changes after the new reading holds for about a second, so
 *   HDR and other settings don't flicker on and off as the phone moves.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { Platform } from 'react-native';
import { CommonResolutions, useFrameOutput, type CameraController, type Frame } from 'react-native-vision-camera';
import { scheduleOnRN } from 'react-native-worklets';

import { analyseScene, estimateTemperature, lumaStats, type LumaStats, type Scene } from './light';

const INITIAL: Scene = { ev100: null, level: 'unknown', light: 'unknown', temperatureK: null, backlit: false, highContrast: false };
const sig = (s: Scene) => `${s.level}|${s.light}|${s.backlit}|${s.highContrast}`;

export function useLightMeter(controller: CameraController | undefined, aperture: number | null, active: boolean) {
  const lumaRef = useRef<LumaStats | null>(null);
  const tempRef = useRef<{ at: number; k: number | null }>({ at: 0, k: null });
  const [scene, setScene] = useState<Scene>(INITIAL);
  const pendingRef = useRef<{ sig: string; count: number }>({ sig: '', count: 0 });

  const onLuma = useCallback((s: LumaStats) => {
    lumaRef.current = s;
  }, []);

  const onFrame = useCallback(
    (frame: Frame) => {
      'worklet';
      try {
        if (frame.isValid && frame.hasPixelBuffer) {
          const videoRange = frame.pixelFormat.endsWith('-video');
          if (frame.isPlanar) {
            const y = frame.getPlanes()[0];
            scheduleOnRN(onLuma, lumaStats(new Uint8Array(y.getPixelBuffer()), y.width, y.height, y.bytesPerRow, videoRange));
          } else if (frame.pixelFormat.startsWith('yuv')) {
            scheduleOnRN(onLuma, lumaStats(new Uint8Array(frame.getPixelBuffer()), frame.width, frame.height, frame.bytesPerRow, videoRange));
          }
        }
      } catch {
        // metering is best-effort; never stall the camera
      } finally {
        frame.dispose();
      }
    },
    [onLuma],
  );

  const frameOutput = useFrameOutput({
    targetResolution: CommonResolutions.VGA_4_3,
    pixelFormat: 'yuv',
    dropFramesWhileBusy: true,
    onFrame,
    onFrameDropped: () => {},
  });

  useEffect(() => {
    if (!active) return;
    const tick = () => {
      const c = controller;
      let iso = 0;
      let dur = 0;
      let gains: { redGain: number; greenGain: number; blueGain: number } | null = null;
      try {
        if (c) {
          iso = c.iso;
          dur = c.exposureDuration;
          gains = c.whiteBalanceGains;
        }
      } catch {
        /* controller reconfiguring */
      }
      const now = Date.now();
      if (c && gains && Platform.OS === 'ios' && now - tempRef.current.at > 2000) {
        tempRef.current = { at: now, k: estimateTemperature(gains, (t) => c.convertWhiteBalanceTemperatureAndTintValues(t)) };
      }
      const next = analyseScene({ iso, exposureDuration: dur, aperture, temperatureK: tempRef.current.k, wbGains: gains, luma: lumaRef.current });
      setScene((cur) => {
        if (sig(next) === sig(cur)) {
          pendingRef.current = { sig: '', count: 0 };
          return cur.ev100 === next.ev100 ? cur : { ...cur, ev100: next.ev100, temperatureK: next.temperatureK };
        }
        const p = pendingRef.current;
        if (p.sig === sig(next)) p.count++;
        else pendingRef.current = { sig: sig(next), count: 1 };
        return pendingRef.current.count >= 2 || cur.level === 'unknown' ? next : cur;
      });
    };
    tick();
    const id = setInterval(tick, 500);
    return () => clearInterval(id);
  }, [controller, aperture, active]);

  return { frameOutput, scene };
}
