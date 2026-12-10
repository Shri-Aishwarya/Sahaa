/**
 * Voice input for the Talk screen: owns the recorder hook and renders the panel.
 *
 * Rendered only on the client: expo-audio's web player needs browser APIs that
 * do not exist during server-side rendering.
 */
import { useEffect, useState } from 'react';
import { Platform } from 'react-native';

import { VoicePanel } from '@/components/voice-panel';
import { useVoiceRecorder, type VoiceRecorderConfig } from '@/hooks/use-voice-recorder';
import type { VoiceState } from '@/lib/voice/machine';

function useIsClient(): boolean {
  const [client, setClient] = useState(Platform.OS !== 'web');
  useEffect(() => setClient(true), []);
  return client;
}

interface VoiceInputProps extends VoiceRecorderConfig {
  disabled?: boolean;
  onBeforeStart?: () => void;
  onStateChange: (kind: VoiceState['kind']) => void;
  /** Increment to clear a finished state (e.g. after the transcript was sent). */
  acknowledgeSignal: number;
}

export function VoiceInput(props: VoiceInputProps) {
  return useIsClient() ? <VoiceInputClient {...props} /> : null;
}

function VoiceInputClient({ disabled, onBeforeStart, onStateChange, acknowledgeSignal, ...config }: VoiceInputProps) {
  const voice = useVoiceRecorder(config);
  const { acknowledge } = voice;

  useEffect(() => {
    onStateChange(voice.state.kind);
  }, [voice.state.kind, onStateChange]);

  useEffect(() => {
    if (acknowledgeSignal > 0) acknowledge();
  }, [acknowledgeSignal, acknowledge]);

  return (
    <VoicePanel
      voice={voice}
      sttAvailable={config.sttAvailable}
      maxSeconds={config.maxSeconds}
      disabled={disabled}
      onBeforeStart={onBeforeStart}
    />
  );
}
