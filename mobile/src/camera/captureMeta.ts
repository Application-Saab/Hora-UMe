/** The JSON description sent with every UMe-camera capture (read by backend/app/capture.py). */
import type { CameraCapabilities } from './capabilities';
import type { Scene, ShotPlan, VideoPlan } from './light';
import { LOOK_VERSION, type LookParams } from './look';
import type { CorrectionProfile } from './profiles';

export type CaptureMode = 'photo' | 'portrait' | 'night' | 'video';

export interface CaptureMetaInput {
  mode: CaptureMode;
  device: Record<string, unknown>;
  profile: CorrectionProfile;
  caps: CameraCapabilities;
  scene: Scene;
  plan?: ShotPlan;
  videoPlan?: VideoPlan;
  look: LookParams;
  lookApplied: boolean;
  zoom: number;
  flash: string;
  resolution: string;
  renderMs?: number;
  renderError?: string;
  capturedAt?: Date;
}

export function captureMeta(i: CaptureMetaInput) {
  const at = i.capturedAt ?? new Date();
  return {
    source: 'ume-camera',
    mode: i.mode,
    captured_at: at.toISOString(),
    local_hour: at.getHours(), // the server only gets UTC; tags like "Golden hour" need the local time
    look_version: LOOK_VERSION,
    look_applied: i.lookApplied,
    look: i.look,
    portrait: i.mode === 'portrait',
    device: i.device,
    profile: { id: i.profile.id, source: i.profile.source, samples: i.profile.samples },
    calibration: i.profile.calibration,
    camera: {
      position: i.caps.position,
      zoom: Math.round(i.zoom * 100) / 100,
      zoom_label: `${(i.zoom / i.caps.zoom.neutral).toFixed(1)}x`,
      flash: i.flash,
      resolution: i.resolution,
      depth: i.caps.depth,
    },
    scene: i.scene,
    plan: i.plan ? { hdr: i.plan.hdr, exposure_bias: i.plan.exposureBias, low_light_boost: i.plan.lowLightBoost, night_frames: i.plan.nightFrames, reasons: i.plan.reasons } : undefined,
    video: i.videoPlan,
    render_ms: i.renderMs,
    render_error: i.renderError,
  };
}
