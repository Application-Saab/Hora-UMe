import * as Device from 'expo-device';
import { Platform } from 'react-native';

import { modelKey, type DeviceIdentity } from './profiles';

export function deviceIdentity(): DeviceIdentity {
  return {
    manufacturer: Device.manufacturer,
    brand: Device.brand,
    modelName: Device.modelName,
    modelId: Device.modelId,
    os: Platform.OS,
    totalMemory: Device.totalMemory,
    year: Device.deviceYearClass,
  };
}

export function deviceSummary(id: DeviceIdentity) {
  return {
    model_key: modelKey(id),
    label: [id.brand || id.manufacturer, id.modelName].filter(Boolean).join(' '),
    manufacturer: id.manufacturer,
    model: id.modelName,
    model_id: id.modelId,
    os: id.os,
    os_version: Device.osVersion,
  };
}
