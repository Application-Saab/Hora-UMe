import { Directory, File, Paths } from 'expo-file-system';
import * as MediaLibrary from 'expo-media-library';
import * as Sharing from 'expo-sharing';
import { Platform } from 'react-native';

import { getSettings } from './api';

function authHeaders(): Record<string, string> {
  const { apiKey } = getSettings();
  return apiKey ? { Authorization: `Bearer ${apiKey}` } : {};
}

async function webDownload(url: string, filename: string) {
  const res = await fetch(url, { headers: authHeaders() });
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  const blob = await res.blob();
  const href = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = href;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 10_000);
}

async function nativeDownload(url: string, filename: string): Promise<File> {
  const dir = new Directory(Paths.cache, 'ume');
  if (!dir.exists) dir.create({ intermediates: true });
  const dest = new File(dir, filename);
  if (dest.exists) dest.delete();
  return File.downloadFileAsync(url, dest, { headers: authHeaders() });
}

/** Download a file and open the share sheet (native) or save it (web). */
export async function downloadAndShare(url: string, filename: string, mimeType: string) {
  if (Platform.OS === 'web') return webDownload(url, filename);
  const file = await nativeDownload(url, filename);
  if (await Sharing.isAvailableAsync()) {
    await Sharing.shareAsync(file.uri, { mimeType, dialogTitle: filename });
  }
}

/** Save an image to the phone's photo library (web: downloads it). Returns a user-facing message. */
export async function saveImageToLibrary(url: string, filename: string): Promise<string> {
  if (Platform.OS === 'web') {
    await webDownload(url, filename);
    return 'Downloaded';
  }
  const perm = await MediaLibrary.requestPermissionsAsync(true);
  if (!perm.granted) throw new Error('Allow UMe to add photos to your library in Settings.');
  const file = await nativeDownload(url, filename);
  await MediaLibrary.Asset.create(file.uri);
  return 'Saved to your photos';
}
