/**
 * History: past conversations, newest first. Open one to read its messages,
 * or delete it. Deleting a conversation keeps the memories you approved.
 * Functional layout only; visual design comes later.
 */
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, RefreshControl, StyleSheet, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppText, Button, Card, Notice, usePalette } from '@/components/ui';
import { api, ApiError, type Conversation, type Turn } from '@/lib/api';

const EXTRACTION_LABELS: Record<Conversation['extraction_status'], string> = {
  not_started: '',
  completed: 'நினைவுகள் தேடப்பட்டன · Checked for memories',
  skipped: 'நினைவுகள் தேடப்படவில்லை · Not checked for memories',
  failed: 'நினைவுகளைத் தேட முடியவில்லை · Memory check failed',
  simulated: 'சோதனைத் தரவு · TEST suggestion (not AI)',
};

function formatDate(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString();
}

function errorText(err: unknown): string {
  return err instanceof ApiError ? err.message : String(err);
}

export default function HistoryScreen() {
  const p = usePalette();
  const [items, setItems] = useState<Conversation[]>([]);
  const [total, setTotal] = useState(0);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (offset = 0) => {
    setLoading(true);
    setError(null);
    try {
      const page = await api.listConversations(offset);
      setItems((prev) => (offset === 0 ? page.items : [...prev, ...page.items]));
      setTotal(page.total);
      setNextOffset(page.next_offset);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useFocusEffect(
    useCallback(() => {
      load(0);
    }, [load]),
  );

  return (
    <SafeAreaView style={[styles.fill, { backgroundColor: p.background }]} edges={['top', 'left', 'right']}>
      <FlatList
        data={items}
        keyExtractor={(c) => c.session_id}
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={() => load(0)} />}
        ListHeaderComponent={
          <View style={styles.header}>
            <AppText variant="heading" accessibilityRole="header">
              உரையாடல்கள் · Past conversations
            </AppText>
            <AppText variant="small" color={p.textSecondary}>
              {`${total} உரையாடல்(கள்) · ${total} conversation(s). Deleting a conversation keeps the memories you approved.`}
            </AppText>
            {error ? <Notice tone="error">{error}</Notice> : null}
          </View>
        }
        ListEmptyComponent={
          loading ? undefined : <AppText color={p.textSecondary}>இன்னும் உரையாடல்கள் இல்லை · No conversations yet.</AppText>
        }
        ListFooterComponent={
          nextOffset !== null ? (
            <Button label="மேலும் · Show more" variant="secondary" busy={loading} onPress={() => load(nextOffset)} />
          ) : undefined
        }
        renderItem={({ item }) => <ConversationCard conversation={item} onDeleted={() => load(0)} />}
      />
    </SafeAreaView>
  );
}

function ConversationCard({ conversation, onDeleted }: { conversation: Conversation; onDeleted: () => void }) {
  const p = usePalette();
  const [turns, setTurns] = useState<Turn[] | null>(null);
  const [open, setOpen] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [busy, setBusy] = useState<'open' | 'delete' | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function toggle() {
    if (open) {
      setOpen(false);
      return;
    }
    setBusy('open');
    setError(null);
    try {
      const detail = await api.getConversation(conversation.session_id);
      setTurns(detail.turns);
      setOpen(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  async function remove() {
    setBusy('delete');
    setError(null);
    try {
      await api.deleteConversation(conversation.session_id);
      onDeleted();
    } catch (err) {
      setError(errorText(err));
      setBusy(null);
    }
  }

  const active = conversation.status === 'active';
  const extraction = EXTRACTION_LABELS[conversation.extraction_status];

  return (
    <Card style={styles.card}>
      <AppText variant="label">{formatDate(conversation.started_at)}</AppText>
      <AppText variant="small">
        {active ? 'நடந்து கொண்டிருக்கிறது · In progress' : 'முடிந்தது · Ended'}
        {` · ${conversation.turn_count} செய்திகள் · ${conversation.turn_count} messages`}
      </AppText>
      {extraction ? (
        <AppText variant="small" color={p.textSecondary}>
          {extraction}
        </AppText>
      ) : null}
      {!conversation.transcript_saved ? (
        <AppText variant="small" color={p.textSecondary}>
          உங்கள் அமைப்பின்படி எழுத்துகள் சேமிக்கப்படவில்லை · Text not kept (your privacy setting).
        </AppText>
      ) : null}

      {open && turns ? (
        <View style={[styles.transcript, { borderColor: p.border }]}>
          {turns.length === 0 ? (
            <AppText variant="small" color={p.textSecondary}>
              செய்திகள் இல்லை · No messages.
            </AppText>
          ) : (
            turns.map((turn) => (
              <View key={turn.turn_id} accessible accessibilityLabel={`${turn.role === 'user' ? 'You said' : 'Sahaa said'}: ${turn.text}`}>
                <AppText variant="small" color={p.textSecondary}>
                  {turn.role === 'user' ? `நீங்கள் · You${turn.input_mode === 'voice' ? ' 🎙️ (voice)' : ''}` : 'சகா · Sahaa'}
                </AppText>
                <AppText selectable>{turn.text}</AppText>
              </View>
            ))
          )}
        </View>
      ) : null}

      {error ? <Notice tone="error">{error}</Notice> : null}

      {confirmDelete ? (
        <View style={styles.actions}>
          <AppText variant="label" color={p.danger}>
            இந்த உரையாடலை நீக்கவா? Delete this conversation permanently? Approved memories are kept.
          </AppText>
          <Button label="ஆம், நீக்கு · Yes, delete" variant="danger" busy={busy === 'delete'} onPress={remove} />
          <Button label="வேண்டாம் · Cancel" variant="secondary" onPress={() => setConfirmDelete(false)} />
        </View>
      ) : (
        <View style={styles.actions}>
          {conversation.transcript_saved ? (
            <Button
              label={open ? 'மூடு · Hide messages' : 'செய்திகளைப் பார் · Show messages'}
              variant="secondary"
              busy={busy === 'open'}
              onPress={toggle}
            />
          ) : null}
          <Button label="நீக்கு · Delete" variant="danger" onPress={() => setConfirmDelete(true)} />
        </View>
      )}
    </Card>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { padding: 16, gap: 12, maxWidth: 800, width: '100%', alignSelf: 'center' },
  header: { gap: 8, marginBottom: 4 },
  card: { gap: 8 },
  transcript: { borderLeftWidth: 4, paddingLeft: 10, gap: 10 },
  actions: { gap: 8 },
});
