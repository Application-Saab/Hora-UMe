/**
 * Background upload queue for camera captures.
 *
 * Shooting never waits for the network: each capture is queued and sent in
 * order, retrying with back-off if the server is unreachable (weak venue
 * Wi-Fi is normal at events). Captures are also saved to the phone's photo
 * library by default, so nothing is lost if the app is closed before upload.
 */
import { File } from 'expo-file-system';

import { api, type CapturedFile } from '../lib/api';

export type JobKind = 'photo' | 'burst' | 'video';

export interface UploadJob {
  id: string;
  kind: JobKind;
  eventId: string;
  files: CapturedFile[];
  capture: object;
  attempts: number;
  error?: string;
}

export interface QueueState {
  pending: number;
  uploading: boolean;
  failed: number;
  done: number;
  lastError: string | null;
}

type Listener = (s: QueueState) => void;

const MAX_ATTEMPTS = 6;
const BACKOFF_MS = [2_000, 5_000, 15_000, 30_000, 60_000];

const jobs: UploadJob[] = [];
const failed: UploadJob[] = [];
let done = 0;
let running = false;
let lastError: string | null = null;
const listeners = new Set<Listener>();

function state(): QueueState {
  return { pending: jobs.length, uploading: running, failed: failed.length, done, lastError };
}

function emit() {
  const s = state();
  listeners.forEach((l) => l(s));
}

export function subscribe(l: Listener): () => void {
  listeners.add(l);
  l(state());
  return () => listeners.delete(l);
}

let seq = 0;
export function enqueue(job: Omit<UploadJob, 'id' | 'attempts'>) {
  jobs.push({ ...job, id: `${Date.now()}-${seq++}`, attempts: 0 });
  emit();
  void pump();
}

export function retryFailed() {
  while (failed.length) {
    const j = failed.shift()!;
    j.attempts = 0;
    jobs.push(j);
  }
  emit();
  void pump();
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

function cleanup(job: UploadJob) {
  for (const f of job.files) {
    try {
      const file = new File(f.uri);
      if (file.exists) file.delete();
    } catch {
      /* temp files are cleared by the OS anyway */
    }
  }
}

async function send(job: UploadJob) {
  if (job.kind === 'photo') return api.uploadCapture(job.eventId, job.files[0], job.capture);
  if (job.kind === 'burst') return api.uploadBurst(job.eventId, job.files, job.capture);
  return api.uploadVideo(job.eventId, job.files[0], job.capture);
}

async function pump() {
  if (running) return;
  running = true;
  emit();
  try {
    while (jobs.length) {
      const job = jobs[0];
      try {
        await send(job);
        jobs.shift();
        done++;
        lastError = null;
        cleanup(job);
      } catch (e) {
        const err = e as Error & { status?: number };
        job.attempts++;
        job.error = err.message;
        lastError = err.message;
        // 409 = already uploaded (a retry after a dropped response): treat as done.
        if (err.status === 409) {
          jobs.shift();
          done++;
          cleanup(job);
        } else if (job.attempts >= MAX_ATTEMPTS || (err.status && err.status >= 400 && err.status < 500)) {
          failed.push(jobs.shift()!);
        } else {
          emit();
          await sleep(BACKOFF_MS[Math.min(job.attempts - 1, BACKOFF_MS.length - 1)]);
        }
      }
      emit();
    }
  } finally {
    running = false;
    emit();
  }
}
