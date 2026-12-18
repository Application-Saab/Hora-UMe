import AsyncStorage from '@react-native-async-storage/async-storage';
import { Platform } from 'react-native';

export type EventStatus = 'empty' | 'ready' | 'processing' | 'done' | 'error';

export interface UEvent {
  id: string;
  name: string;
  event_type: string;
  event_date: string | null;
  created_at: string;
  default_style: string;
  default_intensity: number;
  target_count: number | null;
  status: EventStatus;
  progress: number;
  status_message: string | null;
  photo_count: number;
  best_count: number;
  approved_count: number;
  duplicate_count: number;
  cover_photo_id: string | null;
  video_count?: number;
}

export type ReviewStatus = 'pending' | 'approved' | 'rejected';

export interface Photo {
  id: string;
  event_id: string;
  filename: string;
  width: number;
  height: number;
  taken_at: string | null;
  analyzed: boolean;
  quality_score: number | null;
  aesthetic_score: number | null;
  moment_score: number | null;
  overall_score: number | null;
  face_count: number;
  issues: string[] | null;
  is_best: boolean;
  rank: number | null;
  duplicate_of: string | null;
  duplicate_group: number | null;
  moment_index: number | null;
  selection_reason: string | null;
  edit_style: string | null;
  edit_intensity: number | null;
  review_status: ReviewStatus;
  favourite: boolean;
  metrics?: Record<string, unknown> | null;
  capture?: Record<string, unknown> | null;
}

export type VideoStatus = 'queued' | 'processing' | 'done' | 'error';

export interface Video {
  id: string;
  event_id: string;
  filename: string;
  size_bytes: number;
  created_at: string;
  taken_at: string | null;
  status: VideoStatus;
  status_message: string | null;
  duration: number | null;
  width: number | null;
  height: number | null;
  face_count: number;
  metrics: {
    stabilised?: boolean;
    shake_before?: number;
    shake_after?: number;
    flicker_before?: number;
    flicker_after?: number;
    thumbnail_time?: number;
    faces?: { max_faces: number; seconds_with_faces: number; first_face_at: number | null };
  } | null;
}

/** Per-phone correction learned by the server (see backend/app/calibration.py). */
export interface CameraCalibration {
  model_key: string;
  label: string;
  samples: number;
  events: number;
  exposure_ev: number;
  warmth: number;
  tint: number;
  saturation: number;
}

/** A file on the phone to upload: a captured photo, burst frame or video. */
export interface CapturedFile {
  uri: string;
  name: string;
  mimeType: string;
}

export interface Style {
  key: string;
  name: string;
  description: string;
}

/** Someone at the event, by name (stands in for accounts until Phase 3). */
export interface Guest {
  id: string;
  name: string;
  photo_id: string | null;
  box: number[] | null;
}

export interface ReactionSummary {
  emoji: string;
  count: number;
  mine: boolean;
  names: string[];
}

export interface TagHolder {
  guest: Guest | null;
  photo_id: string | null;
  box: number[] | null; // the person in that photo: x, y, w, h from 0 to 1
  source: 'auto' | 'guest' | null;
  set_by: string | null;
  set_at: string | null;
  score: number | null;
}

export type TagKind = 'moment' | 'award';

export type TagStatus = 'now' | 'scene' | 'phase2' | 'guests' | 'custom';

/** One of the 100 tags UMe knows (GET /tag-catalogue). */
export interface CatalogueEntry {
  key: string;
  name: string;
  emoji: string;
  kind: TagKind;
  status: TagStatus;
  description: string;
  auto: boolean;
  /** the event's tag, when the event already has this one */
  tag_id: string | null;
}

export interface CatalogueGroup {
  name: string;
  tags: CatalogueEntry[];
}

export interface Tag {
  id: string;
  event_id: string;
  key: string;
  name: string;
  emoji: string;
  kind: TagKind;
  detector: string | null;
  auto: boolean;
  description: string | null;
  /** now: UMe finds the photos; scene / phase2: guests tag them until UMe learns to; guests / custom: always by hand */
  status: TagStatus;
  group: string | null;
  photo_count: number;
  cover_photo_id: string | null;
  preview_photo_ids: string[];
  holder: TagHolder | null;
  reactions: ReactionSummary[];
}

export interface TaggedPhoto {
  photo_tag_id: string;
  photo_id: string;
  width: number;
  height: number;
  score: number;
  source: 'auto' | 'manual';
  box: number[] | null;
  is_best: boolean;
  added_by: string | null;
  reactions: ReactionSummary[];
}

export interface TagActivity {
  id: string;
  action: string;
  text: string;
  guest_name: string | null;
  photo_id: string | null;
  created_at: string;
}

export interface TagDetail extends Tag {
  photos: TaggedPhoto[];
  activity: TagActivity[];
}

export interface PhotoTag {
  tag_id: string;
  name: string;
  emoji: string;
  kind: TagKind;
  photo_tag_id: string;
  source: 'auto' | 'manual';
  box: number[] | null;
  holder_here: boolean;
  reactions: ReactionSummary[];
}

export const REACTIONS = ['❤️', '😂', '🔥', '👏', '😮', '🙌'];

export type PhotoFilter = 'all' | 'best' | 'duplicates' | 'rejected' | 'approved' | 'issues';

export interface UploadAsset {
  uri: string;
  fileName?: string | null;
  mimeType?: string | null;
  file?: Blob | null; // web only
}

const KEY_URL = 'ume.apiUrl';
const KEY_TOKEN = 'ume.apiKey';

function defaultUrl() {
  if (process.env.EXPO_PUBLIC_API_URL) return process.env.EXPO_PUBLIC_API_URL;
  if (Platform.OS === 'web' && typeof window !== 'undefined') {
    return `${window.location.protocol}//${window.location.hostname}:8000`;
  }
  return 'http://localhost:8000';
}

let baseUrl = defaultUrl();
let apiKey = process.env.EXPO_PUBLIC_API_KEY ?? '';
let loaded = false;

export async function loadSettings() {
  if (loaded) return { baseUrl, apiKey };
  const [u, k] = await Promise.all([AsyncStorage.getItem(KEY_URL), AsyncStorage.getItem(KEY_TOKEN)]);
  if (u) baseUrl = u;
  if (k !== null) apiKey = k;
  loaded = true;
  return { baseUrl, apiKey };
}

export async function saveSettings(url: string, key: string) {
  baseUrl = url.replace(/\/+$/, '');
  apiKey = key.trim();
  await AsyncStorage.multiSet([
    [KEY_URL, baseUrl],
    [KEY_TOKEN, apiKey],
  ]);
}

export function getSettings() {
  return { baseUrl, apiKey };
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

function authHeaders(): Record<string, string> {
  return apiKey ? { Authorization: `Bearer ${apiKey}` } : {};
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  await loadSettings();
  let res: Response;
  try {
    res = await fetch(`${baseUrl}${path}`, {
      ...init,
      headers: { ...authHeaders(), ...(init.headers as Record<string, string> | undefined) },
    });
  } catch {
    throw new ApiError(0, `Can't reach the UMe server at ${baseUrl}. Check Settings.`);
  }
  if (!res.ok) {
    let msg = res.statusText;
    try {
      const body = await res.json();
      msg = typeof body.detail === 'string' ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* keep status text */
    }
    throw new ApiError(res.status, msg || `Request failed (${res.status})`);
  }
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

const json = (method: string, body?: unknown): RequestInit => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: body === undefined ? undefined : JSON.stringify(body),
});

function q(params: Record<string, string | null | undefined>) {
  const u = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v) u.set(k, v);
  const s = u.toString();
  return s ? `?${s}` : '';
}

/** Square picture of one person in a photo (face or upper body). */
export function cropUrl(photoId: string, box: number[], size = 256) {
  return imageUrl(`/photos/${photoId}/crop`, { box: box.map((v) => v.toFixed(4)).join(','), size });
}

/** URL for an image endpoint; the key goes in the query so image components can load it. */
export function imageUrl(path: string, params: Record<string, string | number | boolean | undefined> = {}) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined) q.set(k, String(v));
  if (apiKey) q.set('key', apiKey);
  const qs = q.toString();
  return `${baseUrl}${path}${qs ? `?${qs}` : ''}`;
}

export const api = {
  health: () => request<{ ok: boolean }>('/health'),
  styles: () => request<Style[]>('/styles'),
  events: () => request<UEvent[]>('/events'),
  event: (id: string) => request<UEvent>(`/events/${id}`),
  createEvent: (body: { name: string; event_type: string; event_date?: string | null; default_style: string; target_count?: number | null }) =>
    request<UEvent>('/events', json('POST', body)),
  updateEvent: (id: string, body: Partial<Pick<UEvent, 'name' | 'event_type' | 'event_date' | 'default_style' | 'default_intensity' | 'target_count'>>) =>
    request<UEvent>(`/events/${id}`, json('PATCH', body)),
  deleteEvent: (id: string) => request<void>(`/events/${id}`, { method: 'DELETE' }),
  process: (id: string) => request<UEvent>(`/events/${id}/process`, { method: 'POST' }),
  photos: (id: string, filter: PhotoFilter = 'all', tag?: string) =>
    request<Photo[]>(`/events/${id}/photos?filter=${filter}${tag ? `&tag=${tag}` : ''}`),
  applyStyle: (id: string, style?: string, intensity?: number) =>
    request<UEvent>(`/events/${id}/apply-style`, json('POST', { style, intensity })),
  bulkReview: (id: string, photo_ids: string[], status: ReviewStatus) =>
    request<Photo[]>(`/events/${id}/review`, json('POST', { photo_ids, status })),
  photo: (id: string) => request<Photo>(`/photos/${id}`),
  setEdit: (id: string, style?: string, intensity?: number) => request<Photo>(`/photos/${id}/edit`, json('PUT', { style, intensity })),
  review: (id: string, status: ReviewStatus) => request<Photo>(`/photos/${id}/review`, json('PUT', { status })),
  setBest: (id: string, is_best: boolean) => request<Photo>(`/photos/${id}/selection`, json('PUT', { is_best })),
  favourite: (id: string, value: boolean) => request<Photo>(`/photos/${id}/favourite?value=${value}`, { method: 'PUT' }),
  deletePhoto: (id: string) => request<void>(`/photos/${id}`, { method: 'DELETE' }),

  // event tags
  guests: (eventId: string) => request<Guest[]>(`/events/${eventId}/guests`),
  addGuest: (eventId: string, name: string) => request<Guest>(`/events/${eventId}/guests`, json('POST', { name })),
  tags: (eventId: string, me?: string | null) => request<Tag[]>(`/events/${eventId}/tags${q({ guest_id: me })}`),
  tag: (id: string, me?: string | null) => request<TagDetail>(`/tags/${id}${q({ guest_id: me })}`),
  createTag: (
    eventId: string,
    body: { name?: string; catalogue_key?: string; emoji?: string; kind?: TagKind; guest_id?: string | null; photo_id?: string },
  ) => request<TagDetail>(`/events/${eventId}/tags`, json('POST', body)),
  /** The tag catalogue, grouped; with an event, only the tags that suit it, each marked if the event has it. */
  catalogue: (eventId?: string, all = false) =>
    request<CatalogueGroup[]>(`/tag-catalogue${q({ event_id: eventId, all: all ? 'true' : undefined })}`),
  updateTag: (id: string, body: { name?: string; emoji?: string }) => request<Tag>(`/tags/${id}`, json('PATCH', body)),
  deleteTag: (id: string) => request<void>(`/tags/${id}`, { method: 'DELETE' }),
  tagPhoto: (tagId: string, photoId: string, me?: string | null, box?: number[] | null) =>
    request<TagDetail>(`/tags/${tagId}/photos`, json('POST', { photo_id: photoId, guest_id: me, box })),
  untagPhoto: (tagId: string, photoId: string, me?: string | null) =>
    request<TagDetail>(`/tags/${tagId}/photos/${photoId}${q({ guest_id: me })}`, { method: 'DELETE' }),
  reassign: (tagId: string, body: { guest_id?: string | null; photo_id?: string | null; box?: number[] | null; by_guest_id?: string | null; mode?: 'give' | 'name' }) =>
    request<TagDetail>(`/tags/${tagId}/holder`, json('PUT', body)),
  react: (tagId: string, me: string, emoji: string, photoId?: string) =>
    request<ReactionSummary[]>(`/tags/${tagId}/reactions`, json('POST', { guest_id: me, emoji, photo_id: photoId })),
  photoTags: (photoId: string, me?: string | null) => request<PhotoTag[]>(`/photos/${photoId}/tags${q({ guest_id: me })}`),

  videos: (eventId: string) => request<Video[]>(`/events/${eventId}/videos`),
  video: (id: string) => request<Video>(`/videos/${id}`),
  deleteVideo: (id: string) => request<void>(`/videos/${id}`, { method: 'DELETE' }),
  cameraProfiles: () => request<CameraCalibration[]>('/camera/profiles'),

  /** One UMe-camera photo with its capture description (phone, scene, settings, look). */
  async uploadCapture(eventId: string, file: CapturedFile, capture: object) {
    const form = new FormData();
    form.append('files', { uri: file.uri, name: file.name, type: file.mimeType } as unknown as Blob);
    form.append('capture', JSON.stringify(capture));
    return request<{ added: Photo[]; skipped: { filename: string; reason: string }[] }>(`/events/${eventId}/photos`, { method: 'POST', body: form });
  },

  /** Night shot: the burst frames are merged on the server into one photo. */
  async uploadBurst(eventId: string, frames: CapturedFile[], capture: object) {
    const form = new FormData();
    for (const f of frames) form.append('files', { uri: f.uri, name: f.name, type: f.mimeType } as unknown as Blob);
    form.append('capture', JSON.stringify(capture));
    return request<Photo>(`/events/${eventId}/bursts`, { method: 'POST', body: form });
  },

  async uploadVideo(eventId: string, file: CapturedFile, capture: object) {
    const form = new FormData();
    form.append('file', { uri: file.uri, name: file.name, type: file.mimeType } as unknown as Blob);
    form.append('capture', JSON.stringify(capture));
    return request<Video>(`/events/${eventId}/videos`, { method: 'POST', body: form });
  },

  /** Upload in small batches so large events don't time out. */
  async upload(eventId: string, assets: UploadAsset[], onProgress?: (done: number, total: number) => void) {
    const added: Photo[] = [];
    const skipped: { filename: string; reason: string }[] = [];
    const batch = 8;
    for (let i = 0; i < assets.length; i += batch) {
      const form = new FormData();
      assets.slice(i, i + batch).forEach((a, j) => {
        const name = a.fileName || `photo_${i + j + 1}.jpg`;
        if (Platform.OS === 'web' && a.file) {
          form.append('files', a.file, name);
        } else {
          // React Native's FormData accepts { uri, name, type } file parts
          form.append('files', { uri: a.uri, name, type: a.mimeType || 'image/jpeg' } as unknown as Blob);
        }
      });
      const res = await request<{ added: Photo[]; skipped: { filename: string; reason: string }[] }>(
        `/events/${eventId}/photos`,
        { method: 'POST', body: form },
      );
      added.push(...res.added);
      skipped.push(...res.skipped);
      onProgress?.(Math.min(i + batch, assets.length), assets.length);
    }
    return { added, skipped };
  },
};

export const EVENT_TYPES: { key: string; label: string; emoji: string }[] = [
  { key: 'birthday', label: 'Birthday', emoji: '🎂' },
  { key: 'wedding', label: 'Wedding', emoji: '💍' },
  { key: 'anniversary', label: 'Anniversary', emoji: '💐' },
  { key: 'family_gathering', label: 'Family gathering', emoji: '🏡' },
  { key: 'reunion', label: "Friends' reunion", emoji: '🥂' },
  { key: 'office_party', label: 'Office party', emoji: '🎉' },
  { key: 'other', label: 'Other', emoji: '📸' },
];

export const eventEmoji = (t: string) => EVENT_TYPES.find((e) => e.key === t)?.emoji ?? '📸';

export const ISSUE_LABELS: Record<string, string> = {
  blurry: 'Blurry',
  too_dark: 'Too dark',
  overexposed: 'Overexposed',
  eyes_closed: 'Eyes closed',
  noisy: 'Noisy',
};
