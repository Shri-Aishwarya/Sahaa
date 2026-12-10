/**
 * Push-to-talk state machine (pure; no React Native imports, so it is unit
 * tested with Node's built-in test runner: `npm run test:unit`).
 *
 * Privacy rules it encodes:
 * - Recording only starts from an explicit user action (START), never on its own.
 * - Every recording state can be cancelled; cancelling discards the audio.
 * - Losing focus / going to the background while recording cancels it
 *   (INTERRUPTED) - there is no hidden or background recording.
 * - A transcript is never sent automatically: it is handed to the composer
 *   for the user to review, edit and send.
 */

export type VoiceState =
  | { kind: 'idle' }
  | { kind: 'requesting_permission' }
  | { kind: 'permission_denied'; canAskAgain: boolean }
  | { kind: 'starting' }
  | { kind: 'recording' }
  | { kind: 'stopping' }
  /** Recorded and kept on the device only (e.g. speech recognition unavailable). */
  | { kind: 'recorded'; uri: string; durationMs: number; reason: 'stt_unavailable' }
  | { kind: 'transcribing'; uri: string; durationMs: number }
  /** Transcript handed to the composer; the audio file has been deleted. */
  | { kind: 'transcribed'; text: string }
  | { kind: 'failed'; message: string; retryable: boolean; uri: string | null; durationMs: number }
  /** Recording stopped by the user, the time limit or an interruption; audio discarded. */
  | { kind: 'cancelled'; reason: 'user' | 'interrupted' | 'too_short' };

export type VoiceEvent =
  | { type: 'START' }
  | { type: 'PERMISSION_GRANTED' }
  | { type: 'PERMISSION_DENIED'; canAskAgain: boolean }
  | { type: 'RECORDING_STARTED' }
  | { type: 'START_FAILED'; message: string }
  | { type: 'STOP' }
  | { type: 'STOPPED'; uri: string | null; durationMs: number; sttAvailable: boolean }
  | { type: 'CANCEL' }
  | { type: 'INTERRUPTED' }
  | { type: 'TRANSCRIBED'; text: string }
  | { type: 'TRANSCRIBE_FAILED'; message: string; retryable: boolean }
  | { type: 'RETRY' }
  | { type: 'DISCARD' }
  | { type: 'DONE' };

export const initialVoiceState: VoiceState = { kind: 'idle' };

/** Shorter clips are treated as accidental taps and discarded. */
export const MIN_RECORDING_MS = 500;

/** States in which the microphone may be open. */
export function isCapturing(state: VoiceState): boolean {
  return state.kind === 'starting' || state.kind === 'recording' || state.kind === 'stopping';
}

/** States holding an audio file that must be deleted when left. */
export function heldAudioUri(state: VoiceState): string | null {
  switch (state.kind) {
    case 'recorded':
    case 'transcribing':
      return state.uri;
    case 'failed':
      return state.uri;
    default:
      return null;
  }
}

export function voiceReducer(state: VoiceState, event: VoiceEvent): VoiceState {
  switch (event.type) {
    case 'START':
      return state.kind === 'idle' ||
        state.kind === 'permission_denied' ||
        state.kind === 'cancelled' ||
        state.kind === 'transcribed' ||
        (state.kind === 'failed' && state.uri === null)
        ? { kind: 'requesting_permission' }
        : state;

    case 'PERMISSION_GRANTED':
      return state.kind === 'requesting_permission' ? { kind: 'starting' } : state;

    case 'PERMISSION_DENIED':
      return state.kind === 'requesting_permission'
        ? { kind: 'permission_denied', canAskAgain: event.canAskAgain }
        : state;

    case 'RECORDING_STARTED':
      return state.kind === 'starting' ? { kind: 'recording' } : state;

    case 'START_FAILED':
      return state.kind === 'starting' || state.kind === 'requesting_permission'
        ? { kind: 'failed', message: event.message, retryable: true, uri: null, durationMs: 0 }
        : state;

    case 'STOP':
      return state.kind === 'recording' ? { kind: 'stopping' } : state;

    case 'STOPPED': {
      if (state.kind !== 'stopping' && state.kind !== 'recording') return state;
      if (!event.uri) {
        return { kind: 'failed', message: 'The recording could not be saved.', retryable: true, uri: null, durationMs: 0 };
      }
      if (event.durationMs < MIN_RECORDING_MS) return { kind: 'cancelled', reason: 'too_short' };
      return event.sttAvailable
        ? { kind: 'transcribing', uri: event.uri, durationMs: event.durationMs }
        : { kind: 'recorded', uri: event.uri, durationMs: event.durationMs, reason: 'stt_unavailable' };
    }

    case 'CANCEL':
      return isCapturing(state) || state.kind === 'requesting_permission' || state.kind === 'transcribing'
        ? { kind: 'cancelled', reason: 'user' }
        : state;

    case 'INTERRUPTED':
      return isCapturing(state) || state.kind === 'requesting_permission'
        ? { kind: 'cancelled', reason: 'interrupted' }
        : state;

    case 'TRANSCRIBED':
      return state.kind === 'transcribing' ? { kind: 'transcribed', text: event.text } : state;

    case 'TRANSCRIBE_FAILED':
      return state.kind === 'transcribing'
        ? { kind: 'failed', message: event.message, retryable: event.retryable, uri: state.uri, durationMs: state.durationMs }
        : state;

    case 'RETRY':
      return state.kind === 'failed' && state.uri && state.retryable
        ? { kind: 'transcribing', uri: state.uri, durationMs: state.durationMs }
        : state;

    case 'DISCARD':
      return state.kind === 'recorded' || state.kind === 'failed' || state.kind === 'permission_denied'
        ? { kind: 'idle' }
        : state;

    case 'DONE':
      return state.kind === 'transcribed' || state.kind === 'cancelled' ? { kind: 'idle' } : state;
  }
}

/** Plain-language status for each state (Tamil · English), for UI and screen readers. */
export function describeVoiceState(state: VoiceState): string {
  switch (state.kind) {
    case 'idle':
      return 'மைக் அணைக்கப்பட்டுள்ளது · Microphone off';
    case 'requesting_permission':
      return 'மைக் அனுமதி கேட்கிறது… · Asking for microphone permission…';
    case 'permission_denied':
      return 'மைக் அனுமதி இல்லை · Microphone permission not given';
    case 'starting':
      return 'தொடங்குகிறது… · Starting…';
    case 'recording':
      return '● பதிவு செய்கிறது — பேசுங்கள் · Recording — speak now';
    case 'stopping':
      return 'நிறுத்துகிறது… · Stopping…';
    case 'recorded':
      return 'பதிவு முடிந்தது · Recorded (kept on this device only)';
    case 'transcribing':
      return 'எழுத்தாக மாற்றுகிறது… · Turning your voice into text…';
    case 'transcribed':
      return 'சரிபார்த்து அனுப்புங்கள் · Check the text below, then send';
    case 'failed':
      return 'முடியவில்லை · Something went wrong';
    case 'cancelled':
      return state.reason === 'too_short'
        ? 'மிகக் குறுகிய பதிவு — நீக்கப்பட்டது · Too short — discarded'
        : 'ரத்து செய்யப்பட்டது — எதுவும் சேமிக்கப்படவில்லை · Cancelled — nothing was kept';
  }
}

export function formatDuration(ms: number): string {
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

/** Map a recording file name / Blob type to the audio MIME type the backend accepts. */
export function audioMimeType(uri: string, blobType?: string | null): string | null {
  const fromBlob = (blobType ?? '').split(';')[0].trim().toLowerCase();
  if (fromBlob.startsWith('audio/')) return fromBlob;
  const extension = uri.split('?')[0].split('.').pop()?.toLowerCase();
  switch (extension) {
    case 'aac':
      return 'audio/aac';
    case 'wav':
      return 'audio/wav';
    case 'm4a':
    case 'mp4':
      return 'audio/mp4';
    case 'webm':
      return 'audio/webm';
    case 'ogg':
    case 'opus':
      return 'audio/ogg';
    case 'mp3':
      return 'audio/mpeg';
    default:
      return null;
  }
}
