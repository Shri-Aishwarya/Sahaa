/**
 * Push-to-talk recorder: expo-audio + the pure state machine in lib/voice/machine.
 *
 * - The microphone opens only after the user taps Record and grants permission.
 * - Recording stops on Stop, at the time limit, on Cancel, when the app goes to
 *   the background, or when the screen loses focus. No background recording.
 * - The clip lives in the app cache; it is deleted after transcription, on
 *   discard/cancel, and when the screen unmounts.
 * - A transcript is handed to `onTranscript`; it is never sent automatically.
 */
import {
  requestRecordingPermissionsAsync,
  setAudioModeAsync,
  useAudioPlayer,
  useAudioPlayerStatus,
  useAudioRecorder,
  useAudioRecorderState,
} from 'expo-audio';
import { useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AppState } from 'react-native';

import { api, ApiError } from '@/lib/api';
import { deleteRecording, prepareRecording } from '@/lib/voice/audio-file';
import {
  heldAudioUri,
  initialVoiceState,
  isCapturing,
  voiceReducer,
  type VoiceEvent,
  type VoiceState,
} from '@/lib/voice/machine';
import { VOICE_RECORDING_OPTIONS } from '@/lib/voice/recording-options';

export interface VoiceRecorderConfig {
  sttAvailable: boolean;
  maxSeconds: number;
  maxBytes: number;
  /** Returns the active conversation id, starting one if needed. */
  ensureSession: () => Promise<string>;
  onTranscript: (text: string) => void;
}

function message(err: unknown): string {
  return err instanceof Error ? err.message : String(err);
}

export function useVoiceRecorder(config: VoiceRecorderConfig) {
  const recorder = useAudioRecorder(VOICE_RECORDING_OPTIONS);
  const recorderState = useAudioRecorderState(recorder, 250);
  const player = useAudioPlayer(null);
  const playerStatus = useAudioPlayerStatus(player);

  const [state, setState] = useState<VoiceState>(initialVoiceState);
  const machine = useRef<VoiceState>(initialVoiceState);
  const configRef = useRef(config);
  configRef.current = config;
  const abortRef = useRef<AbortController | null>(null);
  const sawRecording = useRef(false);
  const limitTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Read through a function so TypeScript does not narrow across awaits.
  const current = useCallback((): VoiceState => machine.current, []);

  // Synchronous transitions so async steps can check whether they were cancelled.
  const send = useCallback((event: VoiceEvent): VoiceState => {
    const next = voiceReducer(machine.current, event);
    machine.current = next;
    setState(next);
    return next;
  }, []);

  const clearLimitTimer = () => {
    if (limitTimer.current) clearTimeout(limitTimer.current);
    limitTimer.current = null;
  };

  const releaseMicrophone = useCallback(async () => {
    clearLimitTimer();
    try {
      await setAudioModeAsync({ allowsRecording: false });
    } catch {
      // Audio session already released.
    }
  }, []);

  const transcribe = useCallback(
    async (uri: string) => {
      const { ensureSession, maxBytes, onTranscript } = configRef.current;
      try {
        const prepared = await prepareRecording(uri);
        if (!prepared.mimeType) throw new ApiError(0, 'AUDIO_FORMAT', 'This recording format cannot be sent.');
        if (prepared.size > maxBytes) throw new ApiError(413, 'AUDIO_TOO_LARGE', 'The recording is too large to send.');
        const sessionId = await ensureSession();
        if (current().kind !== 'transcribing') return;
        const controller = new AbortController();
        abortRef.current = controller;
        const result = await api.transcribe(sessionId, prepared.mimeType, prepared.upload, controller.signal);
        abortRef.current = null;
        if (current().kind !== 'transcribing') return; // cancelled meanwhile
        deleteRecording(uri);
        send({ type: 'TRANSCRIBED', text: result.text });
        onTranscript(result.text);
      } catch (err) {
        abortRef.current = null;
        if (current().kind !== 'transcribing') return;
        const apiError = err instanceof ApiError ? err : null;
        send({
          type: 'TRANSCRIBE_FAILED',
          message: apiError?.message ?? message(err),
          retryable: apiError ? apiError.retryable : false,
        });
      }
    },
    [send],
  );

  const finishRecording = useCallback(async () => {
    if (current().kind !== 'stopping' && current().kind !== 'recording') return;
    const durationMs = Math.max(recorder.getStatus().durationMillis, recorder.currentTime * 1000);
    try {
      await recorder.stop();
    } catch {
      // Already stopped (time limit).
    }
    await releaseMicrophone();
    sawRecording.current = false;
    const uri = recorder.uri;
    const next = send({ type: 'STOPPED', uri, durationMs, sttAvailable: configRef.current.sttAvailable });
    if (next.kind === 'transcribing') transcribe(next.uri);
    else if (next.kind === 'cancelled' || next.kind === 'failed') deleteRecording(uri);
  }, [recorder, releaseMicrophone, send, transcribe]);

  const start = useCallback(async () => {
    if (send({ type: 'START' }).kind !== 'requesting_permission') return;
    player.pause();
    try {
      const permission = await requestRecordingPermissionsAsync();
      if (current().kind !== 'requesting_permission') return;
      if (!permission.granted) {
        send({ type: 'PERMISSION_DENIED', canAskAgain: permission.canAskAgain });
        return;
      }
      send({ type: 'PERMISSION_GRANTED' });
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true, allowsBackgroundRecording: false });
      await recorder.prepareToRecordAsync();
      if (current().kind !== 'starting') {
        await releaseMicrophone();
        return;
      }
      const { maxSeconds } = configRef.current;
      sawRecording.current = false;
      recorder.record({ forDuration: maxSeconds });
      send({ type: 'RECORDING_STARTED' });
      // Backstop for the native time limit.
      limitTimer.current = setTimeout(() => {
        if (current().kind === 'recording') {
          send({ type: 'STOP' });
          finishRecording();
        }
      }, maxSeconds * 1000 + 750);
    } catch (err) {
      await releaseMicrophone();
      send({ type: 'START_FAILED', message: `Could not start the microphone: ${message(err)}` });
    }
  }, [finishRecording, player, recorder, releaseMicrophone, send]);

  const stop = useCallback(() => {
    if (send({ type: 'STOP' }).kind === 'stopping') finishRecording();
  }, [finishRecording, send]);

  /** Abandon whatever is in progress and delete the audio. */
  const abandon = useCallback(
    async (event: 'CANCEL' | 'INTERRUPTED') => {
      const before = machine.current;
      const after = send({ type: event });
      if (after === before) return;
      abortRef.current?.abort();
      abortRef.current = null;
      if (isCapturing(before)) {
        try {
          await recorder.stop();
        } catch {
          // not recording
        }
        await releaseMicrophone();
        deleteRecording(recorder.uri);
      }
      deleteRecording(heldAudioUri(before));
    },
    [recorder, releaseMicrophone, send],
  );

  const cancel = useCallback(() => abandon('CANCEL'), [abandon]);
  const abandonRef = useRef(abandon);
  abandonRef.current = abandon;

  const discard = useCallback(() => {
    const uri = heldAudioUri(machine.current);
    player.pause();
    if (send({ type: 'DISCARD' }).kind === 'idle') deleteRecording(uri);
  }, [player, send]);

  const retry = useCallback(() => {
    const next = send({ type: 'RETRY' });
    if (next.kind === 'transcribing') transcribe(next.uri);
  }, [send, transcribe]);

  /** Clear a finished state (after the transcript was sent, or a cancel notice was read). */
  const acknowledge = useCallback(() => {
    send({ type: 'DONE' });
  }, [send]);

  const togglePlayback = useCallback(async () => {
    const uri = heldAudioUri(machine.current);
    if (!uri) return;
    if (playerStatus.playing) {
      player.pause();
      return;
    }
    await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true });
    player.replace({ uri });
    await player.seekTo(0);
    player.play();
  }, [player, playerStatus.playing]);

  // The native time limit stopped the recorder: finish as if Stop was pressed.
  useEffect(() => {
    if (recorderState.isRecording) sawRecording.current = true;
    if (current().kind === 'recording' && sawRecording.current && !recorderState.isRecording) {
      send({ type: 'STOP' });
      finishRecording();
    }
  }, [recorderState.isRecording, finishRecording, send]);

  // No recording in the background. Only while the microphone is open: the
  // permission dialog itself changes AppState on Android and iOS.
  useEffect(() => {
    const subscription = AppState.addEventListener('change', (next) => {
      if (next !== 'active' && isCapturing(machine.current)) abandonRef.current('INTERRUPTED');
    });
    return () => subscription.remove();
  }, []);

  // Leaving the screen stops recording; unmounting deletes any held clip.
  useFocusEffect(
    useCallback(() => {
      return () => {
        if (isCapturing(machine.current)) abandonRef.current('INTERRUPTED');
      };
    }, []),
  );
  useEffect(
    () => () => {
      clearLimitTimer();
      abortRef.current?.abort();
      deleteRecording(heldAudioUri(machine.current));
    },
    [],
  );

  return {
    state,
    durationMs: recorderState.durationMillis,
    metering: recorderState.metering,
    playing: playerStatus.playing,
    start,
    stop,
    cancel,
    discard,
    retry,
    acknowledge,
    togglePlayback,
  };
}
