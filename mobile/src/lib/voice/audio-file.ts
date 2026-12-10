/**
 * Native (iOS/Android) handling of a finished recording.
 *
 * The recorder writes to the app's cache directory. The clip is read once for
 * upload and deleted as soon as it is no longer needed (after transcription,
 * on discard or cancel). Nothing is copied elsewhere.
 */
import { fetch as expoFetch } from 'expo/fetch';
import { File } from 'expo-file-system';

import type { AudioUpload } from '@/lib/api';
import { audioMimeType } from '@/lib/voice/machine';

export interface PreparedRecording {
  mimeType: string | null;
  size: number;
  upload: AudioUpload;
}

export async function prepareRecording(uri: string): Promise<PreparedRecording> {
  const file = new File(uri);
  if (!file.exists) throw new Error('The recording file is missing.');
  return {
    mimeType: audioMimeType(uri),
    size: file.size ?? 0,
    upload: async (url, init) => {
      const bytes = new Uint8Array(await file.arrayBuffer());
      return (await expoFetch(url, { method: 'POST', headers: init.headers, body: bytes, signal: init.signal })) as unknown as Response;
    },
  };
}

/** Delete a recording file. Safe to call more than once. */
export function deleteRecording(uri: string | null | undefined): void {
  if (!uri) return;
  try {
    const file = new File(uri);
    if (file.exists) file.delete();
  } catch {
    // Already gone, or not a file URI: nothing to clean up.
  }
}
