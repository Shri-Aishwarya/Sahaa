/**
 * Push-to-talk controls and status. Functional layout using the shared UI
 * components only; visual design comes later.
 *
 * Tap "Speak" to start, "Stop" to finish, "Cancel" to discard. The microphone
 * state is always shown in words, not only colour, and announced to screen readers.
 */
import { useEffect } from 'react';
import { AccessibilityInfo, Linking, Platform, StyleSheet, View } from 'react-native';

import { AppText, Button, Card, Notice, usePalette } from '@/components/ui';
import type { useVoiceRecorder } from '@/hooks/use-voice-recorder';
import { describeVoiceState, formatDuration } from '@/lib/voice/machine';

type Recorder = ReturnType<typeof useVoiceRecorder>;

export function VoicePanel({
  voice,
  sttAvailable,
  maxSeconds,
  disabled,
  onBeforeStart,
}: {
  voice: Recorder;
  sttAvailable: boolean;
  maxSeconds: number;
  disabled?: boolean;
  onBeforeStart?: () => void;
}) {
  const p = usePalette();
  const { state } = voice;
  const status = describeVoiceState(state);

  useEffect(() => {
    if (state.kind !== 'idle') AccessibilityInfo.announceForAccessibility(status);
  }, [state.kind, status]);

  // Cancel notices clear themselves.
  useEffect(() => {
    if (state.kind !== 'cancelled') return;
    const timer = setTimeout(voice.acknowledge, 4000);
    return () => clearTimeout(timer);
  }, [state.kind, voice.acknowledge]);

  const start = () => {
    onBeforeStart?.();
    voice.start();
  };

  if (state.kind === 'recording' || state.kind === 'starting' || state.kind === 'stopping') {
    const level = state.kind === 'recording' && voice.metering !== undefined ? Math.max(0, Math.min(1, (voice.metering + 60) / 60)) : 0;
    return (
      <Card style={[styles.card, { borderColor: p.danger, borderWidth: 2 }]}>
        <View accessibilityLiveRegion="polite">
          <AppText variant="label" color={p.danger}>
            {status}
          </AppText>
          <AppText>
            {`🎙️ மைக் இயக்கத்தில் · Microphone ON — ${formatDuration(voice.durationMs)} / ${formatDuration(maxSeconds * 1000)}`}
          </AppText>
        </View>
        <View
          accessibilityElementsHidden
          importantForAccessibility="no-hide-descendants"
          style={[styles.meterTrack, { backgroundColor: p.backgroundElement, borderColor: p.border }]}>
          <View style={[styles.meterFill, { width: `${Math.round(level * 100)}%`, backgroundColor: p.danger }]} />
        </View>
        <View style={styles.row}>
          <Button
            label="■ நிறுத்து · Stop"
            onPress={voice.stop}
            busy={state.kind !== 'recording'}
            style={styles.grow}
            accessibilityHint="Stops recording"
          />
          <Button label="ரத்து · Cancel" variant="secondary" onPress={voice.cancel} accessibilityHint="Stops and deletes this recording" />
        </View>
      </Card>
    );
  }

  if (state.kind === 'requesting_permission' || state.kind === 'transcribing') {
    return (
      <Card style={styles.card}>
        <View accessibilityLiveRegion="polite">
          <AppText variant="label">{status}</AppText>
        </View>
        {state.kind === 'transcribing' ? (
          <AppText variant="small">மைக் அணைக்கப்பட்டது · Microphone off. Your recording is being sent for transcription.</AppText>
        ) : null}
        <Button label="ரத்து · Cancel" variant="secondary" onPress={voice.cancel} />
      </Card>
    );
  }

  if (state.kind === 'permission_denied') {
    const web = Platform.OS === 'web';
    return (
      <Card style={styles.card}>
        <View accessibilityLiveRegion="polite">
          <AppText variant="label">{status}</AppText>
        </View>
        <Notice tone="warning">
          மைக் அனுமதி இல்லாமல் குரலில் பேச முடியாது. Sahaa needs microphone permission to hear you. It
          only listens while you press Speak. You can keep typing instead.
        </Notice>
        {web ? (
          <AppText variant="small">Allow the microphone using the icon in the browser&apos;s address bar, then try again.</AppText>
        ) : null}
        <View style={styles.row}>
          {state.canAskAgain || web ? (
            <Button label="மீண்டும் முயற்சி · Try again" onPress={start} style={styles.grow} />
          ) : (
            <Button label="அமைப்புகளைத் திற · Open settings" onPress={() => Linking.openSettings()} style={styles.grow} />
          )}
          <Button label="எழுதுகிறேன் · Type instead" variant="secondary" onPress={voice.discard} />
        </View>
      </Card>
    );
  }

  if (state.kind === 'recorded') {
    return (
      <Card style={styles.card}>
        <AppText variant="label">{`${status} — ${formatDuration(state.durationMs)}`}</AppText>
        <Notice tone="warning">
          குரல் எழுத்தாக மாற்றும் சேவை இன்னும் இணைக்கப்படவில்லை. Speech recognition is not connected on this
          server yet, so your voice cannot be turned into text. You can play the recording back to check the
          microphone. It has not been sent anywhere and is deleted when you press Delete.
        </Notice>
        <View style={styles.row}>
          <Button
            label={voice.playing ? '■ நிறுத்து · Stop playback' : '▶ கேளுங்கள் · Play back'}
            variant="secondary"
            onPress={voice.togglePlayback}
            style={styles.grow}
          />
          <Button label="நீக்கு · Delete" variant="danger" onPress={voice.discard} />
        </View>
      </Card>
    );
  }

  if (state.kind === 'failed') {
    return (
      <Card style={styles.card}>
        <Notice tone="error">{`${status}: ${state.message}`}</Notice>
        <View style={styles.row}>
          {state.uri && state.retryable ? (
            <Button label="மீண்டும் · Try again" onPress={voice.retry} style={styles.grow} />
          ) : null}
          {state.uri ? (
            <Button label={voice.playing ? '■ Stop' : '▶ Play back'} variant="secondary" onPress={voice.togglePlayback} />
          ) : null}
          <Button label={state.uri ? 'நீக்கு · Delete' : 'சரி · OK'} variant="secondary" onPress={voice.discard} />
        </View>
      </Card>
    );
  }

  return (
    <View style={styles.idle}>
      {state.kind === 'transcribed' ? <Notice>{status}</Notice> : null}
      {state.kind === 'cancelled' ? <Notice>{status}</Notice> : null}
      <Button
        label="🎙️ பேசுங்கள் · Speak"
        onPress={start}
        disabled={disabled}
        accessibilityHint={`Starts recording. Recording stops after ${maxSeconds} seconds, or when you press Stop.`}
      />
      <AppText variant="small" color={p.textSecondary}>
        {sttAvailable
          ? 'மைக் அணைக்கப்பட்டுள்ளது. நீங்கள் அழுத்தும்போது மட்டுமே பதிவாகும். Microphone off — it records only after you press Speak. You will see the text before it is sent.'
          : 'மைக் அணைக்கப்பட்டுள்ளது. Microphone off. Speech recognition is not connected on this server yet: you can test recording and playback, but please type your messages.'}
      </AppText>
    </View>
  );
}

const styles = StyleSheet.create({
  card: { marginHorizontal: 16, marginBottom: 8, gap: 10 },
  idle: { gap: 6 },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: 10 },
  grow: { flexGrow: 1 },
  meterTrack: { height: 12, borderRadius: 6, borderWidth: 1, overflow: 'hidden' },
  meterFill: { height: '100%' },
});
