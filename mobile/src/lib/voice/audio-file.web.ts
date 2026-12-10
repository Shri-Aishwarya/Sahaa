/**
 * Web handling of a finished recording. The browser recorder produces an
 * in-memory `blob:` URL; it is uploaded and then released.
 */
import type { AudioUpload } from '@/lib/api';
import { audioMimeType } from '@/lib/voice/machine';

export interface PreparedRecording {
  mimeType: string | null;
  size: number;
  upload: AudioUpload;
}

export async function prepareRecording(uri: string): Promise<PreparedRecording> {
  const blob = await (await fetch(uri)).blob();
  return {
    mimeType: audioMimeType(uri, blob.type),
    size: blob.size,
    upload: (url, init) => fetch(url, { method: 'POST', headers: init.headers, body: blob, signal: init.signal }),
  };
}

export function deleteRecording(uri: string | null | undefined): void {
  if (uri && uri.startsWith('blob:')) {
    try {
      URL.revokeObjectURL(uri);
    } catch {
      // ignore
    }
  }
}
