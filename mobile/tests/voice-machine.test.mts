// Unit tests for the push-to-talk state machine. Run: `npm run test:unit`
// (Node's built-in test runner with native TypeScript type stripping; no extra dependencies).
import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  audioMimeType,
  describeVoiceState,
  formatDuration,
  heldAudioUri,
  initialVoiceState,
  isCapturing,
  MIN_RECORDING_MS,
  voiceReducer,
  type VoiceEvent,
  type VoiceState,
} from '../src/lib/voice/machine.ts';

function run(events: VoiceEvent[], from: VoiceState = initialVoiceState): VoiceState {
  return events.reduce(voiceReducer, from);
}

const toRecording: VoiceEvent[] = [{ type: 'START' }, { type: 'PERMISSION_GRANTED' }, { type: 'RECORDING_STARTED' }];

test('happy path with speech recognition: record, stop, transcribe, hand text to composer', () => {
  let state = run(toRecording);
  assert.deepEqual(state, { kind: 'recording' });
  assert.equal(isCapturing(state), true);
  state = run([{ type: 'STOP' }, { type: 'STOPPED', uri: 'file:///a.aac', durationMs: 3000, sttAvailable: true }], state);
  assert.deepEqual(state, { kind: 'transcribing', uri: 'file:///a.aac', durationMs: 3000 });
  assert.equal(heldAudioUri(state), 'file:///a.aac');
  state = voiceReducer(state, { type: 'TRANSCRIBED', text: 'வணக்கம்' });
  assert.deepEqual(state, { kind: 'transcribed', text: 'வணக்கம்' });
  assert.equal(heldAudioUri(state), null);
  assert.deepEqual(voiceReducer(state, { type: 'DONE' }), { kind: 'idle' });
});

test('without speech recognition the clip stays on the device for playback and is never transcribed', () => {
  const state = run([...toRecording, { type: 'STOP' }, { type: 'STOPPED', uri: 'blob:x', durationMs: 2000, sttAvailable: false }]);
  assert.deepEqual(state, { kind: 'recorded', uri: 'blob:x', durationMs: 2000, reason: 'stt_unavailable' });
  assert.equal(voiceReducer(state, { type: 'TRANSCRIBED', text: 'fake' }), state, 'no transcript can appear');
  assert.equal(voiceReducer(state, { type: 'RETRY' }), state);
  assert.deepEqual(voiceReducer(state, { type: 'DISCARD' }), { kind: 'idle' });
});

test('recording never starts without an explicit START and granted permission', () => {
  assert.equal(voiceReducer(initialVoiceState, { type: 'PERMISSION_GRANTED' }), initialVoiceState);
  assert.equal(voiceReducer(initialVoiceState, { type: 'RECORDING_STARTED' }), initialVoiceState);
  const denied = run([{ type: 'START' }, { type: 'PERMISSION_DENIED', canAskAgain: false }]);
  assert.deepEqual(denied, { kind: 'permission_denied', canAskAgain: false });
  assert.equal(voiceReducer(denied, { type: 'RECORDING_STARTED' }), denied);
  assert.equal(isCapturing(denied), false);
  assert.deepEqual(voiceReducer(denied, { type: 'START' }), { kind: 'requesting_permission' });
});

test('cancel works from every capturing state and while transcribing', () => {
  for (const prefix of [[{ type: 'START' }], [{ type: 'START' }, { type: 'PERMISSION_GRANTED' }], toRecording, [...toRecording, { type: 'STOP' }]] as VoiceEvent[][]) {
    assert.deepEqual(run([...prefix, { type: 'CANCEL' }]), { kind: 'cancelled', reason: 'user' });
  }
  const transcribing = run([...toRecording, { type: 'STOP' }, { type: 'STOPPED', uri: 'f', durationMs: 900, sttAvailable: true }]);
  assert.deepEqual(voiceReducer(transcribing, { type: 'CANCEL' }), { kind: 'cancelled', reason: 'user' });
  // A late result after cancelling is ignored.
  const cancelled = voiceReducer(transcribing, { type: 'CANCEL' });
  assert.equal(voiceReducer(cancelled, { type: 'TRANSCRIBED', text: 'late' }), cancelled);
});

test('going to the background while recording cancels it (no hidden recording)', () => {
  assert.deepEqual(run([...toRecording, { type: 'INTERRUPTED' }]), { kind: 'cancelled', reason: 'interrupted' });
  assert.equal(voiceReducer(initialVoiceState, { type: 'INTERRUPTED' }), initialVoiceState);
});

test('very short clips are discarded as accidental taps', () => {
  const state = run([...toRecording, { type: 'STOP' }, { type: 'STOPPED', uri: 'f', durationMs: MIN_RECORDING_MS - 1, sttAvailable: true }]);
  assert.deepEqual(state, { kind: 'cancelled', reason: 'too_short' });
});

test('a missing file after stopping is a failure, not a silent success', () => {
  const state = run([...toRecording, { type: 'STOP' }, { type: 'STOPPED', uri: null, durationMs: 4000, sttAvailable: true }]);
  assert.equal(state.kind, 'failed');
});

test('retryable transcription failure keeps the clip for retry; non-retryable does not allow retry', () => {
  const transcribing = run([...toRecording, { type: 'STOP' }, { type: 'STOPPED', uri: 'f', durationMs: 1500, sttAvailable: true }]);
  const retryable = voiceReducer(transcribing, { type: 'TRANSCRIBE_FAILED', message: 'busy', retryable: true });
  assert.deepEqual(voiceReducer(retryable, { type: 'RETRY' }), { kind: 'transcribing', uri: 'f', durationMs: 1500 });
  const fatal = voiceReducer(transcribing, { type: 'TRANSCRIBE_FAILED', message: 'no speech', retryable: false });
  assert.equal(voiceReducer(fatal, { type: 'RETRY' }), fatal);
  assert.equal(heldAudioUri(fatal), 'f', 'the clip must still be deleted on discard');
  assert.deepEqual(voiceReducer(fatal, { type: 'DISCARD' }), { kind: 'idle' });
});

test('a start failure can be retried with START', () => {
  const failed = run([{ type: 'START' }, { type: 'PERMISSION_GRANTED' }, { type: 'START_FAILED', message: 'busy mic' }]);
  assert.equal(failed.kind, 'failed');
  assert.deepEqual(voiceReducer(failed, { type: 'START' }), { kind: 'requesting_permission' });
});

test('every state has a status description', () => {
  const states: VoiceState[] = [
    { kind: 'idle' }, { kind: 'requesting_permission' }, { kind: 'permission_denied', canAskAgain: true },
    { kind: 'starting' }, { kind: 'recording' }, { kind: 'stopping' },
    { kind: 'recorded', uri: 'f', durationMs: 1, reason: 'stt_unavailable' }, { kind: 'transcribing', uri: 'f', durationMs: 1 },
    { kind: 'transcribed', text: 't' }, { kind: 'failed', message: 'm', retryable: false, uri: null, durationMs: 0 },
    { kind: 'cancelled', reason: 'user' }, { kind: 'cancelled', reason: 'too_short' },
  ];
  for (const s of states) assert.ok(describeVoiceState(s).length > 0, s.kind);
});

test('formatDuration and audioMimeType', () => {
  assert.equal(formatDuration(0), '0:00');
  assert.equal(formatDuration(65_400), '1:05');
  assert.equal(audioMimeType('file:///x/rec.aac'), 'audio/aac');
  assert.equal(audioMimeType('file:///x/rec.WAV'), 'audio/wav');
  assert.equal(audioMimeType('file:///x/rec.m4a'), 'audio/mp4');
  assert.equal(audioMimeType('blob:http://localhost/abc', 'audio/webm;codecs=opus'), 'audio/webm');
  assert.equal(audioMimeType('blob:http://localhost/abc', ''), null);
});
