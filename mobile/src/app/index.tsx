/**
 * Talk: a text conversation with Sahaa (development milestone; voice comes later).
 * The microphone is never used here, and the screen says so.
 */
import { useRouter } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import {
  FlatList,
  KeyboardAvoidingView,
  Linking,
  Platform,
  StyleSheet,
  TextInput,
  View,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppText, Button, Card, Notice, usePalette } from '@/components/ui';
import { VoiceInput } from '@/components/voice-input';
import {
  api,
  ApiError,
  type Conversation,
  type InputMode,
  type SafetyResource,
  type SpeechCapabilities,
  type Turn,
} from '@/lib/api';
import { useAppState } from '@/lib/app-state';
import { deviceSpeech } from '@/lib/speech/output';
import type { VoiceState } from '@/lib/voice/machine';

const MAX_CHARS = 2000;

export default function TalkScreen() {
  const router = useRouter();
  const p = usePalette();
  const { profile, fontScale, refreshPendingCount } = useAppState();
  const [conversation, setConversation] = useState<Conversation | null>(null);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [ending, setEnding] = useState(false);
  const [error, setError] = useState<ApiError | null>(null);
  const [isStub, setIsStub] = useState(false);
  const [safety, setSafety] = useState<SafetyResource[]>([]);
  const [endedSummary, setEndedSummary] = useState<{ candidates: number; status: string } | null>(null);
  const [draftMode, setDraftMode] = useState<InputMode>('text');
  const [capabilities, setCapabilities] = useState<SpeechCapabilities | null>(null);
  const [speakingTurnId, setSpeakingTurnId] = useState<string | null>(null);
  const [voiceKind, setVoiceKind] = useState<VoiceState['kind']>('idle');
  const [voiceAck, setVoiceAck] = useState(0);
  const listRef = useRef<FlatList<Turn>>(null);
  const conversationRef = useRef<Conversation | null>(null);
  conversationRef.current = conversation;

  const active = conversation?.status === 'active';
  const speechRate = profile?.speech_speed ?? 1;
  const sttAvailable = capabilities?.speech_to_text.available ?? false;
  const maxSeconds = capabilities?.speech_to_text.max_recording_seconds ?? 60;

  useEffect(() => {
    api
      .getSpeechCapabilities()
      .then(setCapabilities)
      .catch(() => setCapabilities(null)); // treated as "speech recognition unavailable"
  }, []);

  /** The active conversation, starting a new one if needed. */
  const ensureSession = useCallback(async (): Promise<string> => {
    const existing = conversationRef.current;
    if (existing && existing.status === 'active') return existing.session_id;
    const session = await api.startConversation();
    conversationRef.current = session;
    setConversation(session);
    setTurns([]);
    setEndedSummary(null);
    return session.session_id;
  }, []);

  const onTranscript = useCallback((text: string) => {
    // The user reviews (and may edit) the transcript before sending.
    setDraft((prev) => (prev.trim() ? `${prev.trim()} ${text}` : text));
    setDraftMode('voice');
  }, []);
  const voiceBusy = voiceKind === 'recording' || voiceKind === 'starting' || voiceKind === 'stopping' || voiceKind === 'transcribing';

  function stopSpeaking() {
    deviceSpeech.stop();
    setSpeakingTurnId(null);
  }

  function speak(turn: Turn) {
    if (speakingTurnId === turn.turn_id) {
      stopSpeaking();
      return;
    }
    setSpeakingTurnId(turn.turn_id);
    deviceSpeech.speak(turn.text, {
      rate: speechRate,
      onDone: () => setSpeakingTurnId((id) => (id === turn.turn_id ? null : id)),
    });
  }

  async function send() {
    const text = draft.trim();
    if (!text || sending) return;
    setSending(true);
    setError(null);
    try {
      const sessionId = await ensureSession();
      const mode = draftMode;
      const result = await api.sendMessage(sessionId, text, mode);
      setConversation(result.conversation);
      setTurns((prev) => [...prev, result.user_turn, result.assistant_turn]);
      setIsStub(result.is_stub_reply);
      setSafety(result.safety_resources);
      setDraft('');
      setDraftMode('text');
      setVoiceAck((n) => n + 1);
      // Spoke to Sahaa -> hear the reply (Stop is always available).
      if (mode === 'voice') speak(result.assistant_turn);
      requestAnimationFrame(() => listRef.current?.scrollToEnd({ animated: true }));
    } catch (err) {
      // Nothing was stored on the server; the draft stays so the user can retry.
      setError(err instanceof ApiError ? err : new ApiError(0, 'UNKNOWN', String(err)));
    } finally {
      setSending(false);
    }
  }

  async function end() {
    if (!conversation) return;
    stopSpeaking();
    setEnding(true);
    setError(null);
    try {
      const result = await api.endConversation(conversation.session_id);
      setConversation(result.conversation);
      setEndedSummary({
        candidates: result.candidate_memory_ids.length,
        status: result.conversation.extraction_status,
      });
      setSafety([]);
      await refreshPendingCount();
    } catch (err) {
      setError(err instanceof ApiError ? err : new ApiError(0, 'UNKNOWN', String(err)));
    } finally {
      setEnding(false);
    }
  }

  function newConversation() {
    stopSpeaking();
    setDraftMode('text');
    setConversation(null);
    setTurns([]);
    setEndedSummary(null);
    setSafety([]);
    setError(null);
  }

  return (
    <SafeAreaView style={[styles.fill, { backgroundColor: p.background }]} edges={['top', 'left', 'right']}>
      <KeyboardAvoidingView
        style={styles.fill}
        behavior={Platform.OS === 'ios' ? 'padding' : undefined}
        keyboardVerticalOffset={Platform.OS === 'ios' ? 60 : 0}>
        <View style={styles.header}>
          <AppText variant="heading" accessibilityRole="header">
            சகாவுடன் பேசுங்கள் · Talk with Sahaa
          </AppText>
          <Notice>
            பேசலாம் அல்லது எழுதலாம் · Speak or type. The microphone is only on while you are recording, and
            you always see the text before it is sent.
          </Notice>
          {conversation && conversation.injected_memory_ids.length > 0 ? (
            <AppText variant="small" color={p.textSecondary}>
              {`இந்த உரையாடலில் ${conversation.injected_memory_ids.length} சேமித்த நினைவுகள் · Using ${conversation.injected_memory_ids.length} saved ${conversation.injected_memory_ids.length === 1 ? 'memory' : 'memories'} you approved.`}
            </AppText>
          ) : null}
          {isStub ? (
            <Notice>
              சோதனை முறை: இந்தப் பதில்கள் AI அல்ல. Development mode: replies are placeholders, not AI. The
              server has no AI key configured.
            </Notice>
          ) : null}
        </View>

        <FlatList
          ref={listRef}
          data={turns}
          keyExtractor={(turn) => turn.turn_id}
          contentContainerStyle={styles.list}
          ListEmptyComponent={
            <AppText color={p.textSecondary}>
              {profile ? `வணக்கம் ${profile.display_name}! ` : ''}இன்னைக்கு எப்படி இருக்கீங்க? Type a message
              below to start.
            </AppText>
          }
          renderItem={({ item }) => (
            <Bubble turn={item} speaking={speakingTurnId === item.turn_id} onSpeak={() => speak(item)} />
          )}
          onContentSizeChange={() => listRef.current?.scrollToEnd({ animated: false })}
        />

        {safety.length > 0 ? <SafetyCard resources={safety} /> : null}

        {endedSummary ? (
          <Card style={styles.footerCard}>
            <AppText variant="label">உரையாடல் முடிந்தது · Conversation ended</AppText>
            {endedSummary.status === 'simulated' && endedSummary.candidates > 0 ? (
              <Notice tone="warning">
                சோதனைத் தரவு · TEST DATA: this suggestion was not made by AI. It copies a sentence you typed
                (development mode).
              </Notice>
            ) : null}
            {endedSummary.candidates > 0 ? (
              <>
                <AppText variant="small">
                  நினைவில் வைக்க {endedSummary.candidates} விஷயம்(கள்) — நீங்கள் ஒப்புக்கொண்டால் மட்டுமே
                  சேமிக்கப்படும். {endedSummary.candidates} thing(s) to review; nothing is saved unless you
                  approve it.
                </AppText>
                <Button label="நினைவுகளைப் பார் · Review memories" onPress={() => router.navigate('/memories')} />
              </>
            ) : (
              <AppText variant="small">
                {endedSummary.status === 'failed'
                  ? 'நினைவுகளைத் தேட முடியவில்லை. Could not look for memories this time.'
                  : 'புதிய நினைவுகள் இல்லை. No new memories to review.'}
              </AppText>
            )}
            <Button label="புதிய உரையாடல் · New conversation" variant="secondary" onPress={newConversation} />
          </Card>
        ) : null}

        {error ? (
          <View style={styles.errorBox}>
            <Notice tone="error">{`${error.message}${error.retryable ? ' — மீண்டும் முயற்சிக்கவும் · Please try again.' : ''}`}</Notice>
          </View>
        ) : null}

        {!endedSummary ? (
          <View style={[styles.composer, { borderColor: p.border, backgroundColor: p.background }]}>
            <VoiceInput
              sttAvailable={sttAvailable}
              maxSeconds={maxSeconds}
              maxBytes={capabilities?.speech_to_text.max_audio_bytes ?? 5_000_000}
              ensureSession={ensureSession}
              onTranscript={onTranscript}
              disabled={sending || ending}
              onBeforeStart={stopSpeaking}
              onStateChange={setVoiceKind}
              acknowledgeSignal={voiceAck}
            />
            {draftMode === 'voice' && draft ? (
              <AppText variant="small" color={p.textSecondary}>
                🎙️ நீங்கள் பேசியது — தேவைப்பட்டால் திருத்துங்கள் · From your voice — correct anything that is wrong
                before sending.
              </AppText>
            ) : null}
            <TextInput
              value={draft}
              onChangeText={(value) => {
                setDraft(value);
                if (!value.trim()) setDraftMode('text');
              }}
              placeholder="இங்கே எழுதுங்கள்… · Type here…"
              placeholderTextColor={p.textSecondary}
              accessibilityLabel="Message to Sahaa"
              multiline
              maxLength={MAX_CHARS}
              editable={!sending}
              style={[
                styles.input,
                { color: p.text, borderColor: p.border, fontSize: 18 * fontScale, minHeight: 52 * fontScale },
              ]}
            />
            <View style={styles.row}>
              <Button
                label="அனுப்பு · Send"
                onPress={send}
                busy={sending}
                disabled={!draft.trim() || voiceBusy}
                style={styles.grow}
              />
              {active && turns.length > 0 ? (
                <Button
                  label="முடி · End"
                  variant="secondary"
                  onPress={end}
                  busy={ending}
                  disabled={sending || voiceBusy}
                  accessibilityHint="Ends this conversation and suggests memories for you to review"
                />
              ) : null}
            </View>
          </View>
        ) : null}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

function Bubble({ turn, speaking, onSpeak }: { turn: Turn; speaking: boolean; onSpeak: () => void }) {
  const p = usePalette();
  const mine = turn.role === 'user';
  return (
    <View
      accessible
      accessibilityLabel={`${mine ? 'You said' : 'Sahaa said'}: ${turn.text}`}
      style={[
        styles.bubble,
        mine
          ? { alignSelf: 'flex-end', backgroundColor: p.accent }
          : { alignSelf: 'flex-start', backgroundColor: p.backgroundElement, borderColor: p.border, borderWidth: 1 },
      ]}>
      <AppText variant="small" color={mine ? p.accentText : p.textSecondary}>
        {mine ? `நீங்கள் · You${turn.input_mode === 'voice' ? ' 🎙️' : ''}` : 'சகா · Sahaa'}
      </AppText>
      <AppText color={mine ? p.accentText : p.text} selectable>
        {turn.text}
      </AppText>
      {!mine ? (
        <Button
          label={speaking ? '■ நிறுத்து · Stop' : '🔊 கேளுங்கள் · Listen'}
          variant="secondary"
          onPress={onSpeak}
          accessibilityHint="Reads this reply aloud using your device's voice"
        />
      ) : null}
    </View>
  );
}

function SafetyCard({ resources }: { resources: SafetyResource[] }) {
  return (
    <Card style={styles.footerCard}>
      <AppText variant="label" accessibilityRole="alert">
        நீங்கள் தனியாக இல்லை · You are not alone
      </AppText>
      <AppText variant="small">
        உங்களுக்கு நம்பிக்கையான ஒருவரிடம் பேசுங்கள். Please talk to someone you trust, or call:
      </AppText>
      {resources.map((r) => (
        <Button
          key={r.phone}
          label={`📞 ${r.phone} — ${r.name}`}
          variant="secondary"
          accessibilityHint={r.description}
          onPress={() => Linking.openURL(`tel:${r.phone}`)}
        />
      ))}
    </Card>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  header: { padding: 16, gap: 8 },
  list: { padding: 16, gap: 12, flexGrow: 1 },
  bubble: { maxWidth: '85%', borderRadius: 16, padding: 12, gap: 2 },
  footerCard: { marginHorizontal: 16, marginBottom: 8 },
  errorBox: { paddingHorizontal: 16, paddingBottom: 8 },
  composer: { borderTopWidth: 1, padding: 12, gap: 10 },
  input: { borderWidth: 2, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 10, maxHeight: 160 },
  row: { flexDirection: 'row', gap: 10 },
  grow: { flex: 1 },
});
