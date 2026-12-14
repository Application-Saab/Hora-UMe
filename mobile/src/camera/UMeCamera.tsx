/**
 * The UMe Camera (Phase 4): photo, portrait, night and video capture that
 * adapts to each phone and to the light, applies the UMe look on the phone,
 * and sends every shot straight into the chosen event.
 *
 * Native only (needs an Expo development build, not Expo Go). The web build
 * uses UMeCamera.web.tsx instead.
 */
import { Image } from 'expo-image';
import * as MediaLibrary from 'expo-media-library';
import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { AppState, Modal, Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { useSafeAreaInsets } from 'react-native-safe-area-context';
import {
  Camera,
  CommonResolutions,
  useCameraDevice,
  useCameraPermission,
  useMicrophonePermission,
  usePhotoOutput,
  useVideoOutput,
  type CameraRef,
  type Constraint,
  type Recorder,
} from 'react-native-vision-camera';

import { Button, Chip, Muted } from '../components/ui';
import { api, type UEvent } from '../lib/api';
import { colors, radius, space } from '../lib/theme';
import { capabilitiesOf, describe, type DeviceLike } from './capabilities';
import { captureMeta, type CaptureMode } from './captureMeta';
import { deviceIdentity, deviceSummary } from './identity';
import { planShot, planVideo } from './light';
import { composeLook } from './look';
import { resolveProfile, type RemoteCalibration } from './profiles';
import { renderLook, savePlain } from './render';
import { DEFAULT_SETTINGS, loadCalibrations, loadSettings, saveCalibrations, saveSettings, type CameraSettings } from './settings';
import { enqueue, retryFailed, subscribe, type QueueState } from './uploadQueue';
import { useLightMeter } from './useLightMeter';

type Flash = 'off' | 'auto' | 'on';
const MODES: { key: Exclude<CaptureMode, 'night'>; label: string }[] = [
  { key: 'photo', label: 'PHOTO' },
  { key: 'portrait', label: 'PORTRAIT' },
  { key: 'video', label: 'VIDEO' },
];

const fmtTime = (s: number) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export default function UMeCamera() {
  const insets = useSafeAreaInsets();
  const cam = useRef<CameraRef>(null);
  const camPerm = useCameraPermission();
  const micPerm = useMicrophonePermission();

  // ---------------------------------------------------------------- events
  const [events, setEvents] = useState<UEvent[]>([]);
  const [eventId, setEventId] = useState<string | null>(null);
  const [eventsError, setEventsError] = useState<string | null>(null);
  const [pickEvent, setPickEvent] = useState(false);
  const [focused, setFocused] = useState(true);
  const [appActive, setAppActive] = useState(AppState.currentState === 'active');

  useFocusEffect(
    useCallback(() => {
      setFocused(true);
      api
        .events()
        .then((evs) => {
          setEvents(evs);
          setEventsError(null);
          setEventId((cur) => (cur && evs.some((e) => e.id === cur) ? cur : evs[0]?.id ?? null));
        })
        .catch((e) => setEventsError(e.message));
      return () => setFocused(false);
    }, []),
  );
  useEffect(() => {
    const sub = AppState.addEventListener('change', (s) => setAppActive(s === 'active'));
    return () => sub.remove();
  }, []);

  // ---------------------------------------------------------------- settings, phone profile
  const [settings, setSettings] = useState<CameraSettings>(DEFAULT_SETTINGS);
  const [calibrations, setCalibrations] = useState<RemoteCalibration[]>([]);
  useEffect(() => {
    loadSettings().then(setSettings);
    loadCalibrations().then(setCalibrations);
    api
      .cameraProfiles()
      .then((c) => {
        setCalibrations(c);
        saveCalibrations(c);
      })
      .catch(() => {});
  }, []);
  const update = (patch: Partial<CameraSettings>) =>
    setSettings((s) => {
      const next = { ...s, ...patch };
      saveSettings(next);
      return next;
    });

  const [position, setPosition] = useState<'back' | 'front'>('back');
  const [mode, setMode] = useState<Exclude<CaptureMode, 'night'>>('photo');
  const [flash, setFlash] = useState<Flash>('off');
  const [torch, setTorch] = useState(false);
  const device = useCameraDevice(position, position === 'back' ? { physicalDevices: ['ultra-wide-angle', 'wide-angle', 'telephoto'] } : undefined);
  const caps = useMemo(() => (device ? capabilitiesOf(device as unknown as DeviceLike) : null), [device]);
  const identity = useMemo(deviceIdentity, []);
  const profile = useMemo(() => resolveProfile(identity, position, calibrations), [identity, position, calibrations]);

  // ---------------------------------------------------------------- outputs
  const photoOutput = usePhotoOutput({
    targetResolution: settings.photoResolution === 'max' ? CommonResolutions.HIGHEST_4_3 : CommonResolutions.UHD_4_3,
    containerFormat: 'jpeg',
    quality: 0.95,
    qualityPrioritization: profile.quirks.qualityPrioritization,
  });
  const videoTarget = settings.videoResolution === '4k' ? CommonResolutions.UHD_16_9 : settings.videoResolution === '720p' ? CommonResolutions.HD_16_9 : CommonResolutions.FHD_16_9;
  const videoOutput = useVideoOutput({ targetResolution: videoTarget, enableAudio: micPerm.hasPermission, fileType: 'mp4' });

  const [controllerReady, setControllerReady] = useState(0);
  const controller = cam.current?.controller;
  const isActive = focused && appActive && camPerm.hasPermission;
  const { frameOutput, scene } = useLightMeter(controller, caps?.aperture ?? null, isActive && controllerReady > 0);

  // ---------------------------------------------------------------- light-aware plan
  const shotPlan = useMemo(
    () => (caps ? planShot(scene, caps, profile.quirks, { hdr: settings.hdr, night: mode === 'portrait' ? 'off' : settings.night, flash }) : null),
    [caps, scene, profile, settings.hdr, settings.night, flash, mode],
  );
  const videoPlan = useMemo(() => (caps ? planVideo(scene, caps, profile, settings.videoFps) : null), [caps, scene, profile, settings.videoFps]);

  const constraints = useMemo<Constraint[]>(() => {
    if (!caps) return [];
    if (mode === 'video') {
      const c: Constraint[] = [{ resolutionBias: videoOutput }, { fps: videoPlan?.fps ?? 30 }];
      if (videoPlan && videoPlan.stabilisation !== 'off') c.push({ videoStabilizationMode: videoPlan.stabilisation });
      return c;
    }
    const c: Constraint[] = [{ resolutionBias: photoOutput }];
    if (caps.photoHDR) c.push({ photoHDR: !!shotPlan?.hdr });
    return c;
  }, [caps, mode, videoOutput, photoOutput, videoPlan, shotPlan?.hdr]);

  // In video mode the light meter's frame stream is left off: many Android phones
  // can't run preview + video + analysis streams at once.
  const outputs = useMemo(() => (mode === 'video' ? [videoOutput] : [photoOutput, frameOutput]), [mode, videoOutput, photoOutput, frameOutput]);

  // ---------------------------------------------------------------- zoom
  const [zoom, setZoom] = useState<number | null>(null);
  useEffect(() => setZoom(null), [device?.id]);
  const neutral = caps?.zoom.neutral ?? 1;
  const goZoom = (z: number) => {
    setZoom(z);
    cam.current?.controller?.setZoom(z).catch(() => {});
  };
  useEffect(() => {
    // Portrait looks best a little tighter (about 2x), like the phone's own portrait mode.
    if (!caps || controllerReady === 0) return;
    const target = mode === 'portrait' ? caps.zoom.stops.find((s) => s.label === '2' || s.label === '3')?.zoom ?? neutral : neutral;
    goZoom(target);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [mode, caps?.deviceId, controllerReady]);

  // ---------------------------------------------------------------- uploads
  const [queue, setQueue] = useState<QueueState>({ pending: 0, uploading: false, failed: 0, done: 0, lastError: null });
  useEffect(() => subscribe(setQueue), []);
  const [lastThumb, setLastThumb] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const say = (msg: string) => {
    setToast(msg);
    setTimeout(() => setToast((t) => (t === msg ? null : t)), 2500);
  };

  const saveLocal = async (uri: string) => {
    if (!settings.saveToLibrary) return;
    try {
      const perm = await MediaLibrary.requestPermissionsAsync(true);
      if (perm.granted) await MediaLibrary.Asset.create(uri);
    } catch {
      /* library save is a convenience; upload still happens */
    }
  };

  // ---------------------------------------------------------------- capture
  const [busy, setBusy] = useState<string | null>(null);
  const [countdown, setCountdown] = useState(0);
  const cancelTimer = useRef(false);
  const [screenFlash, setScreenFlash] = useState(false);
  const [recording, setRecording] = useState<{ recorder: Recorder; started: number } | null>(null);
  const [recSeconds, setRecSeconds] = useState(0);

  const currentZoom = () => {
    try {
      return cam.current?.controller?.zoom ?? zoom ?? neutral;
    } catch {
      return zoom ?? neutral;
    }
  };

  const meta = (m: CaptureMode, lookApplied: boolean, look: ReturnType<typeof composeLook>, extra: { renderMs?: number; renderError?: string; resolution: string }) =>
    captureMeta({
      mode: m, device: deviceSummary(identity), profile, caps: caps!, scene, plan: m === 'video' ? undefined : shotPlan ?? undefined,
      videoPlan: m === 'video' ? videoPlan ?? undefined : undefined, look, lookApplied, zoom: currentZoom(), flash: m === 'video' ? (torch ? 'torch' : 'off') : flash, ...extra,
    });

  const takePhoto = async () => {
    if (!caps || !shotPlan || !eventId) return;
    const look = composeLook(profile.look, shotPlan.look);
    const stamp = new Date();
    const name = `UMe_${stamp.toISOString().replace(/[-:]/g, '').replace(/\..+/, '')}`;
    const useScreenFlash = caps.position === 'front' && !caps.flash && (flash === 'on' || (flash === 'auto' && ['dim', 'dark', 'night'].includes(scene.level)));
    if (useScreenFlash) {
      setScreenFlash(true);
      await sleep(350); // let the screen light the face and auto-exposure settle
    }
    try {
      if (shotPlan.nightFrames > 0 && mode === 'photo') {
        setBusy(`Hold still · 0/${shotPlan.nightFrames}`);
        const files = [];
        for (let i = 0; i < shotPlan.nightFrames; i++) {
          const photo = await photoOutput.capturePhoto({ flashMode: 'off', enableShutterSound: i === 0 }, {});
          files.push({ uri: await savePlain(photo, profile.quirks.maxLookSide), name: `${name}_f${i + 1}.jpg`, mimeType: 'image/jpeg' });
          setBusy(`Hold still · ${i + 1}/${shotPlan.nightFrames}`);
        }
        setLastThumb(files[0].uri);
        enqueue({ kind: 'burst', eventId, files, capture: meta('night', false, look, { resolution: settings.photoResolution }) });
        say(`Night shot: ${files.length} frames will be merged`);
      } else {
        setBusy('Capturing');
        const photo = await photoOutput.capturePhoto(
          { flashMode: caps.flash ? flash : 'off', enableShutterSound: true, enableDepthData: mode === 'portrait' && caps.depth ? true : undefined },
          {},
        );
        setScreenFlash(false);
        setBusy('Applying the UMe look');
        const r = await renderLook(photo, look, profile.quirks.maxLookSide);
        setLastThumb(r.uri);
        await saveLocal(r.uri);
        enqueue({
          kind: 'photo', eventId, files: [{ uri: r.uri, name: `${name}.jpg`, mimeType: 'image/jpeg' }],
          capture: meta(mode, r.lookApplied, look, { renderMs: r.ms, renderError: r.error, resolution: `${r.width}x${r.height}` }),
        });
      }
    } catch (e) {
      say(`Couldn't take the photo: ${(e as Error).message}`);
    } finally {
      setScreenFlash(false);
      setBusy(null);
    }
  };

  const shutter = async () => {
    if (busy || !eventId) return;
    if (mode === 'video') return toggleRecording();
    if (countdown > 0) {
      cancelTimer.current = true;
      return;
    }
    if (settings.timer > 0) {
      cancelTimer.current = false;
      for (let s = settings.timer; s > 0; s--) {
        setCountdown(s);
        await sleep(1000);
        if (cancelTimer.current) {
          setCountdown(0);
          return;
        }
      }
      setCountdown(0);
    }
    await takePhoto();
  };

  const toggleRecording = async () => {
    if (!caps || !videoPlan || !eventId) return;
    const ctrl = cam.current?.controller;
    if (recording) {
      setBusy('Saving video');
      try {
        await recording.recorder.stopRecording();
      } catch (e) {
        setBusy(null);
        say(`Couldn't stop recording: ${(e as Error).message}`);
      }
      return;
    }
    if (!micPerm.hasPermission && micPerm.canRequestPermission) await micPerm.requestPermission();
    const look = composeLook(profile.look, shotPlan?.look);
    const stamp = new Date();
    const capture = meta('video', false, look, { resolution: settings.videoResolution });
    try {
      // Keep colour steady through the clip: lock white balance at the start.
      if (videoPlan.lockWhiteBalance && ctrl) await ctrl.lockCurrentWhiteBalance().catch(() => {});
      const recorder = await videoOutput.createRecorder({});
      await recorder.startRecording(
        async (path) => {
          setRecording(null);
          setBusy(null);
          ctrl?.resetFocus().catch(() => {}); // back to continuous white balance
          const uri = path.startsWith('file://') ? path : `file://${path}`;
          await saveLocal(uri);
          enqueue({ kind: 'video', eventId, files: [{ uri, name: `UMe_${stamp.getTime()}.mp4`, mimeType: 'video/mp4' }], capture });
          say('Video saved: UMe will stabilise and colour it');
        },
        (err) => {
          setRecording(null);
          setBusy(null);
          ctrl?.resetFocus().catch(() => {});
          say(`Recording failed: ${err.message}`);
        },
      );
      setRecording({ recorder, started: Date.now() });
    } catch (e) {
      say(`Couldn't start recording: ${(e as Error).message}`);
    }
  };
  useEffect(() => {
    if (!recording) return;
    const id = setInterval(() => setRecSeconds((Date.now() - recording.started) / 1000), 250);
    return () => {
      clearInterval(id);
      setRecSeconds(0);
    };
  }, [recording]);

  // ---------------------------------------------------------------- UI
  const [showInfo, setShowInfo] = useState(false);
  const [showSettings, setShowSettings] = useState(false);
  const event = events.find((e) => e.id === eventId);

  if (!camPerm.hasPermission) {
    return (
      <View style={[s.center, { paddingTop: insets.top }]}>
        <Text style={s.title}>UMe needs your camera</Text>
        <Muted style={{ textAlign: 'center', marginBottom: space(4) }}>Photos and videos you take here go straight into your event, already looking their best.</Muted>
        <Button label="Allow camera" onPress={() => camPerm.requestPermission()} />
      </View>
    );
  }
  if (!device || !caps) {
    return (
      <View style={s.center}>
        <Muted>Looking for the camera…</Muted>
      </View>
    );
  }

  const exposure = caps.exposureBias.supported && mode !== 'video' ? shotPlan?.exposureBias ?? 0 : undefined;
  const lowLight = mode === 'video' ? !!videoPlan?.lowLightBoost : !!shotPlan?.lowLightBoost;
  const flashIcon = { off: '⚡︎ Off', auto: '⚡︎ Auto', on: '⚡︎ On' }[flash];
  const sceneLabel = mode === 'video' ? [videoPlan?.stabilisation !== 'off' ? 'Stabilised' : null, `${videoPlan?.fps ?? 30} fps`, videoPlan?.note].filter(Boolean).join(' · ') : shotPlan?.label;

  return (
    <View style={s.root}>
      <Camera
        ref={cam}
        style={StyleSheet.absoluteFill}
        device={device}
        isActive={isActive}
        outputs={outputs}
        constraints={constraints}
        exposure={exposure}
        torchMode={mode === 'video' && torch && caps.torch ? 'on' : 'off'}
        enableLowLightBoost={caps.lowLightBoost ? lowLight : undefined}
        enableNativeZoomGesture
        enableNativeTapToFocusGesture
        onStarted={() => setControllerReady((n) => n + 1)}
        onError={(e) => say(e.message)}
      />
      {screenFlash ? <View style={[StyleSheet.absoluteFill, { backgroundColor: '#fff' }]} pointerEvents="none" /> : null}

      {/* top bar */}
      <View style={[s.topBar, { paddingTop: insets.top + space(2) }]}>
        <Pressable onPress={() => setPickEvent(true)} style={s.eventPill}>
          <Text style={s.eventText} numberOfLines={1}>{event ? `▸ ${event.name}` : eventsError ? 'Server unreachable' : 'Choose an event'}</Text>
        </Pressable>
        <View style={{ flexDirection: 'row', gap: space(2) }}>
          {mode === 'video'
            ? caps.torch ? <Chip label={torch ? 'Light on' : 'Light off'} active={torch} onPress={() => setTorch(!torch)} /> : null
            : <Chip label={flashIcon} active={flash !== 'off'} onPress={() => setFlash(flash === 'off' ? 'auto' : flash === 'auto' ? 'on' : 'off')} />}
          <Chip label="⚙︎" onPress={() => setShowSettings(true)} />
          <Chip label="ⓘ" onPress={() => setShowInfo(true)} />
        </View>
      </View>

      {sceneLabel ? (
        <View style={[s.sceneChip, { top: insets.top + 64 }]} pointerEvents="none">
          <Text style={s.sceneText}>{sceneLabel}</Text>
          {shotPlan?.flashHint && mode !== 'video' ? <Text style={[s.sceneText, { color: colors.warning }]}>Very dark: try flash</Text> : null}
        </View>
      ) : null}

      {countdown > 0 ? (
        <View style={s.overlayCenter} pointerEvents="none">
          <Text style={s.countdown}>{countdown}</Text>
        </View>
      ) : null}
      {busy ? (
        <View style={s.busy} pointerEvents="none">
          <Text style={s.busyText}>{busy}</Text>
        </View>
      ) : null}
      {toast ? (
        <View style={[s.toast, { bottom: insets.bottom + 220 }]} pointerEvents="none">
          <Text style={s.toastText}>{toast}</Text>
        </View>
      ) : null}

      {/* bottom controls */}
      <View style={[s.bottom, { paddingBottom: insets.bottom + space(3) }]}>
        <View style={s.zoomRow}>
          {caps.zoom.stops.map((z) => {
            const active = Math.abs((zoom ?? neutral) - z.zoom) < 0.05;
            return (
              <Pressable key={z.label} onPress={() => goZoom(z.zoom)} style={[s.zoomBtn, active && s.zoomBtnActive]}>
                <Text style={[s.zoomText, active && { color: colors.warning }]}>{z.label}{active ? '×' : ''}</Text>
              </Pressable>
            );
          })}
        </View>

        {recording ? <Text style={s.recTime}>● {fmtTime(recSeconds)}</Text> : (
          <View style={s.modeRow}>
            {MODES.map((m) => (
              <Pressable key={m.key} onPress={() => !busy && setMode(m.key)}>
                <Text style={[s.modeText, mode === m.key && s.modeTextActive]}>{m.label}</Text>
              </Pressable>
            ))}
          </View>
        )}

        <View style={s.shutterRow}>
          <Pressable onPress={() => eventId && router.push(`/event/${eventId}`)} style={s.thumb}>
            {lastThumb ? <ThumbImage uri={lastThumb} /> : null}
            {queue.pending ? <Text style={s.badge}>{queue.pending}</Text> : null}
          </Pressable>
          <Pressable
            accessibilityLabel={mode === 'video' ? (recording ? 'Stop recording' : 'Start recording') : 'Take photo'}
            onPress={shutter}
            disabled={!eventId || (!!busy && !recording)}
            style={({ pressed }) => [s.shutter, pressed && { transform: [{ scale: 0.94 }] }, !eventId && { opacity: 0.4 }]}
          >
            <View style={[s.shutterInner, mode === 'video' && { backgroundColor: colors.danger }, recording && s.shutterRec]} />
          </Pressable>
          <Pressable onPress={() => !recording && setPosition(position === 'back' ? 'front' : 'back')} style={s.flip}>
            <Text style={{ color: '#fff', fontSize: 22 }}>⟲</Text>
          </Pressable>
        </View>
        <Text style={s.status}>
          {queue.failed ? `${queue.failed} upload${queue.failed > 1 ? 's' : ''} failed · ` : ''}
          {queue.pending ? `Sending ${queue.pending} to ${event?.name ?? 'event'}…` : queue.done ? `${queue.done} sent to ${event?.name ?? 'event'}` : mode === 'portrait' ? 'UMe softly blurs the background behind people' : ' '}
        </Text>
        {queue.failed ? <Button small variant="ghost" label="Retry uploads" onPress={retryFailed} style={{ alignSelf: 'center' }} /> : null}
      </View>

      {/* event picker */}
      <Modal visible={pickEvent} transparent animationType="fade" onRequestClose={() => setPickEvent(false)}>
        <Pressable style={s.sheetBackdrop} onPress={() => setPickEvent(false)}>
          <View style={s.sheet}>
            <Text style={s.sheetTitle}>Capture into</Text>
            <ScrollView style={{ maxHeight: 360 }}>
              {events.map((e) => (
                <Pressable key={e.id} onPress={() => { setEventId(e.id); setPickEvent(false); }} style={s.sheetRow}>
                  <Text style={[s.sheetRowText, e.id === eventId && { color: colors.primary }]}>{e.name}</Text>
                </Pressable>
              ))}
            </ScrollView>
            <Button variant="secondary" label="New event" onPress={() => { setPickEvent(false); router.push('/event/new'); }} style={{ marginTop: space(3) }} />
          </View>
        </Pressable>
      </Modal>

      {/* settings */}
      <Modal visible={showSettings} transparent animationType="fade" onRequestClose={() => setShowSettings(false)}>
        <Pressable style={s.sheetBackdrop} onPress={() => setShowSettings(false)}>
          <Pressable style={s.sheet} onPress={() => {}}>
            <Text style={s.sheetTitle}>Camera settings</Text>
            <Option label="Timer" value={settings.timer} options={[[0, 'Off'], [3, '3 s'], [10, '10 s']]} onChange={(v) => update({ timer: v as 0 | 3 | 10 })} />
            {caps.photoHDR ? <Option label="HDR" value={settings.hdr} options={[['auto', 'Auto'], ['on', 'On'], ['off', 'Off']]} onChange={(v) => update({ hdr: v as CameraSettings['hdr'] })} /> : null}
            <Option label="Night shots" value={settings.night} options={[['auto', 'Auto'], ['off', 'Off']]} onChange={(v) => update({ night: v as CameraSettings['night'] })} />
            {caps.photoResolutions.length > 1 ? (
              <Option label="Photo size" value={settings.photoResolution} options={caps.photoResolutions.map((r) => [r.key, r.label])} onChange={(v) => update({ photoResolution: v as CameraSettings['photoResolution'] })} />
            ) : null}
            <Option label="Video" value={settings.videoResolution} options={caps.videoResolutions.map((r) => [r.key, r.label])} onChange={(v) => update({ videoResolution: v as CameraSettings['videoResolution'] })} />
            {caps.fps60 ? <Option label="Frame rate" value={settings.videoFps} options={[[30, '30 fps'], [60, '60 fps']]} onChange={(v) => update({ videoFps: v as 30 | 60 })} /> : null}
            <Option label="Also save to my photos" value={settings.saveToLibrary ? 1 : 0} options={[[1, 'Yes'], [0, 'No']]} onChange={(v) => update({ saveToLibrary: v === 1 })} />
          </Pressable>
        </Pressable>
      </Modal>

      {/* what this phone can do */}
      <Modal visible={showInfo} transparent animationType="fade" onRequestClose={() => setShowInfo(false)}>
        <Pressable style={s.sheetBackdrop} onPress={() => setShowInfo(false)}>
          <View style={s.sheet}>
            <Text style={s.sheetTitle}>This phone</Text>
            <Muted>{deviceSummary(identity).label || 'Unknown phone'} · {position === 'back' ? 'rear' : 'front'} camera</Muted>
            <Text style={s.infoHead}>Tuning</Text>
            <Muted>
              {profile.source === 'calibrated'
                ? `${profile.label} profile, fine-tuned from ${profile.samples} UMe photos taken on this model`
                : profile.source === 'builtin' ? `${profile.label} profile (starting values; improves as UMe learns this model)` : 'Neutral profile (learns this model from your events)'}
            </Muted>
            <Text style={s.infoHead}>Capabilities</Text>
            {describe(caps).map((l) => <Muted key={l}>• {l}</Muted>)}
            <Text style={s.infoHead}>Light right now</Text>
            <Muted>
              {scene.ev100 !== null ? `EV ${scene.ev100} · ` : ''}{scene.level} · {scene.light}{scene.temperatureK ? ` (${scene.temperatureK} K)` : ''}{scene.backlit ? ' · backlit' : ''}
            </Muted>
            {shotPlan?.reasons.map((r) => <Muted key={r}>• {r}</Muted>)}
          </View>
        </Pressable>
      </Modal>
    </View>
  );
}

function ThumbImage({ uri }: { uri: string }) {
  return <Image source={{ uri }} style={{ width: '100%', height: '100%', borderRadius: radius.sm }} contentFit="cover" />;
}

function Option<T extends string | number>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange: (v: T) => void }) {
  return (
    <View style={{ marginTop: space(3) }}>
      <Text style={{ color: colors.text, fontWeight: '700', marginBottom: space(2) }}>{label}</Text>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap' }}>
        {options.map(([v, l]) => <Chip key={String(v)} label={l} active={v === value} onPress={() => onChange(v)} style={{ marginBottom: 6 }} />)}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  root: { flex: 1, backgroundColor: '#000' },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', padding: space(6), backgroundColor: colors.bg },
  title: { color: colors.text, fontSize: 22, fontWeight: '800', marginBottom: space(2), textAlign: 'center' },
  topBar: { position: 'absolute', top: 0, left: 0, right: 0, paddingHorizontal: space(3), flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: space(2) },
  eventPill: { flexShrink: 1, backgroundColor: 'rgba(0,0,0,0.45)', borderRadius: 999, paddingHorizontal: space(3), paddingVertical: space(2) },
  eventText: { color: '#fff', fontWeight: '700' },
  sceneChip: { position: 'absolute', alignSelf: 'center', backgroundColor: 'rgba(0,0,0,0.45)', borderRadius: 999, paddingHorizontal: space(3), paddingVertical: 6, alignItems: 'center' },
  sceneText: { color: '#fff', fontSize: 12, fontWeight: '600' },
  overlayCenter: { ...StyleSheet.absoluteFill, alignItems: 'center', justifyContent: 'center' },
  countdown: { color: '#fff', fontSize: 96, fontWeight: '800', textShadowColor: '#000', textShadowRadius: 12 },
  busy: { position: 'absolute', alignSelf: 'center', top: '45%', backgroundColor: 'rgba(0,0,0,0.6)', borderRadius: radius.md, paddingHorizontal: space(4), paddingVertical: space(3) },
  busyText: { color: '#fff', fontWeight: '700' },
  toast: { position: 'absolute', alignSelf: 'center', backgroundColor: 'rgba(20,20,28,0.85)', borderRadius: radius.md, paddingHorizontal: space(4), paddingVertical: space(2), maxWidth: '90%' },
  toastText: { color: '#fff', textAlign: 'center' },
  bottom: { position: 'absolute', left: 0, right: 0, bottom: 0, paddingTop: space(3), backgroundColor: 'rgba(0,0,0,0.35)' },
  zoomRow: { flexDirection: 'row', justifyContent: 'center', gap: space(2), marginBottom: space(3) },
  zoomBtn: { minWidth: 38, height: 38, borderRadius: 19, backgroundColor: 'rgba(0,0,0,0.55)', alignItems: 'center', justifyContent: 'center', paddingHorizontal: 6 },
  zoomBtnActive: { backgroundColor: 'rgba(0,0,0,0.8)' },
  zoomText: { color: '#fff', fontWeight: '700', fontSize: 12 },
  modeRow: { flexDirection: 'row', justifyContent: 'center', gap: space(6), marginBottom: space(3) },
  modeText: { color: 'rgba(255,255,255,0.7)', fontWeight: '700', letterSpacing: 1, fontSize: 13 },
  modeTextActive: { color: colors.warning },
  recTime: { color: colors.danger, textAlign: 'center', fontWeight: '800', fontSize: 16, marginBottom: space(3) },
  shutterRow: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', paddingHorizontal: space(8) },
  thumb: { width: 52, height: 52, borderRadius: radius.sm, backgroundColor: 'rgba(255,255,255,0.15)', borderWidth: 2, borderColor: '#fff' },
  badge: { position: 'absolute', top: -8, right: -8, backgroundColor: colors.primary, color: '#fff', fontSize: 11, fontWeight: '800', borderRadius: 10, minWidth: 20, textAlign: 'center', overflow: 'hidden', paddingHorizontal: 4 },
  shutter: { width: 78, height: 78, borderRadius: 39, borderWidth: 5, borderColor: '#fff', alignItems: 'center', justifyContent: 'center' },
  shutterInner: { width: 60, height: 60, borderRadius: 30, backgroundColor: '#fff' },
  shutterRec: { width: 30, height: 30, borderRadius: 6 },
  flip: { width: 52, height: 52, borderRadius: 26, backgroundColor: 'rgba(255,255,255,0.15)', alignItems: 'center', justifyContent: 'center' },
  status: { color: 'rgba(255,255,255,0.85)', textAlign: 'center', fontSize: 12, marginTop: space(3) },
  sheetBackdrop: { flex: 1, backgroundColor: 'rgba(0,0,0,0.55)', justifyContent: 'flex-end' },
  sheet: { backgroundColor: colors.card, borderTopLeftRadius: radius.lg, borderTopRightRadius: radius.lg, padding: space(5), paddingBottom: space(10) },
  sheetTitle: { color: colors.text, fontSize: 18, fontWeight: '800', marginBottom: space(2) },
  sheetRow: { paddingVertical: space(3), borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border },
  sheetRowText: { color: colors.text, fontSize: 16 },
  infoHead: { color: colors.text, fontWeight: '700', marginTop: space(4), marginBottom: space(1) },
});
