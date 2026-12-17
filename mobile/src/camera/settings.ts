import AsyncStorage from '@react-native-async-storage/async-storage';

import type { RemoteCalibration } from './profiles';

export interface CameraSettings {
  saveToLibrary: boolean;
  photoResolution: 'standard' | 'max';
  videoResolution: '720p' | '1080p' | '4k';
  videoFps: 30 | 60;
  hdr: 'auto' | 'on' | 'off';
  night: 'auto' | 'off';
  timer: 0 | 3 | 10;
}

export const DEFAULT_SETTINGS: CameraSettings = {
  saveToLibrary: true,
  photoResolution: 'standard',
  videoResolution: '1080p',
  videoFps: 30,
  hdr: 'auto',
  night: 'auto',
  timer: 0,
};

const KEY = 'ume.camera.settings';
const CAL_KEY = 'ume.camera.calibrations';

export async function loadSettings(): Promise<CameraSettings> {
  try {
    const raw = await AsyncStorage.getItem(KEY);
    return raw ? { ...DEFAULT_SETTINGS, ...JSON.parse(raw) } : DEFAULT_SETTINGS;
  } catch {
    return DEFAULT_SETTINGS;
  }
}

export function saveSettings(s: CameraSettings) {
  AsyncStorage.setItem(KEY, JSON.stringify(s)).catch(() => {});
}

export async function loadCalibrations(): Promise<RemoteCalibration[]> {
  try {
    const raw = await AsyncStorage.getItem(CAL_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

export function saveCalibrations(c: RemoteCalibration[]) {
  AsyncStorage.setItem(CAL_KEY, JSON.stringify(c)).catch(() => {});
}
