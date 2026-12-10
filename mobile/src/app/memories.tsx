/**
 * Memories: review suggested memories, and inspect, correct, archive or delete
 * saved ones. Only approved memories are ever used in conversation.
 */
import { useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { FlatList, RefreshControl, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppText, Button, Card, Choice, Notice, usePalette } from '@/components/ui';
import { api, ApiError, isSimulatedMemory, type Memory, type MemoryStatus } from '@/lib/api';
import { useAppState } from '@/lib/app-state';
import { CATEGORY_LABELS } from '@/lib/labels';

const TABS: { status: MemoryStatus; label: string }[] = [
  { status: 'pending_approval', label: 'பரிசீலனைக்கு · To review' },
  { status: 'approved', label: 'சேமித்தவை · Saved' },
  { status: 'archived', label: 'காப்பகம் · Archived' },
];

const EXPLAINERS: Record<MemoryStatus, string> = {
  pending_approval:
    'உரையாடலில் இருந்து பரிந்துரைக்கப்பட்டவை. நீங்கள் ஒப்புக்கொள்ளும் வரை பயன்படுத்தப்படாது. Suggested from your conversations — not used until you approve.',
  approved: 'சகா இவற்றை நினைவில் வைத்துப் பேசும். Sahaa uses these in conversation.',
  archived: 'பயன்படுத்தப்படாதவை. Not used in conversation; restore or delete them here.',
};

export default function MemoriesScreen() {
  const p = usePalette();
  const { refreshPendingCount, pendingCount } = useAppState();
  const [tab, setTab] = useState<MemoryStatus>('pending_approval');
  const [items, setItems] = useState<Memory[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(
    async (status: MemoryStatus) => {
      setLoading(true);
      setError(null);
      try {
        const result = await api.listMemories(status);
        setItems(result.items);
      } catch (err) {
        setError(err instanceof ApiError ? err.message : String(err));
      } finally {
        setLoading(false);
      }
      refreshPendingCount();
    },
    [refreshPendingCount],
  );

  useFocusEffect(
    useCallback(() => {
      load(tab);
    }, [load, tab]),
  );

  const onChanged = useCallback(() => load(tab), [load, tab]);

  return (
    <SafeAreaView style={[styles.fill, { backgroundColor: p.background }]} edges={['top', 'left', 'right']}>
      <FlatList
        data={items}
        keyExtractor={(m) => m.memory_id}
        contentContainerStyle={styles.content}
        refreshControl={<RefreshControl refreshing={loading} onRefresh={() => load(tab)} />}
        ListHeaderComponent={
          <View style={styles.header}>
            <AppText variant="heading" accessibilityRole="header">
              நினைவுகள் · Memories
            </AppText>
            <View accessibilityRole="radiogroup" style={styles.tabs}>
              {TABS.map((t) => (
                <Choice
                  key={t.status}
                  label={t.status === 'pending_approval' && pendingCount > 0 ? `${t.label} (${pendingCount})` : t.label}
                  selected={tab === t.status}
                  onPress={() => setTab(t.status)}
                />
              ))}
            </View>
            <AppText variant="small" color={p.textSecondary}>
              {EXPLAINERS[tab]}
            </AppText>
            {error ? <Notice tone="error">{error}</Notice> : null}
          </View>
        }
        ListEmptyComponent={
          loading ? undefined : (
            <AppText color={p.textSecondary}>இங்கே எதுவும் இல்லை · Nothing here yet.</AppText>
          )
        }
        renderItem={({ item }) => <MemoryCard memory={item} onChanged={onChanged} />}
      />
    </SafeAreaView>
  );
}

function MemoryCard({ memory, onChanged }: { memory: Memory; onChanged: () => void }) {
  const p = usePalette();
  const { fontScale } = useAppState();
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [title, setTitle] = useState(memory.title);
  const [content, setContent] = useState(memory.content_ta);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function run(action: string, fn: () => Promise<unknown>) {
    setBusy(action);
    setError(null);
    try {
      await fn();
      setEditing(false);
      setConfirmDelete(false);
      onChanged();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  const inputStyle = [styles.input, { color: p.text, borderColor: p.border, fontSize: 18 * fontScale }];

  return (
    <Card style={styles.card}>
      {isSimulatedMemory(memory) ? (
        <Notice tone="warning">
          சோதனைத் தரவு · TEST DATA — development only, not created by AI. It copies a sentence you typed so
          the review steps can be tried without an AI key.
        </Notice>
      ) : null}
      <AppText variant="small" color={p.textSecondary}>
        {CATEGORY_LABELS[memory.category]}
      </AppText>

      {editing ? (
        <>
          <TextInput value={title} onChangeText={setTitle} maxLength={80} accessibilityLabel="Memory title" style={inputStyle} />
          <TextInput
            value={content}
            onChangeText={setContent}
            maxLength={500}
            multiline
            accessibilityLabel="Memory details"
            style={[inputStyle, { minHeight: 90 }]}
          />
        </>
      ) : (
        <>
          <AppText variant="label">{memory.title}</AppText>
          <AppText>{memory.content_ta}</AppText>
          {memory.content_en ? (
            <AppText variant="small" color={p.textSecondary}>
              {memory.content_en}
            </AppText>
          ) : null}
        </>
      )}

      {memory.source_quote ? (
        <View style={[styles.quote, { borderColor: p.border }]}>
          <AppText variant="small" color={p.textSecondary}>
            நீங்கள் சொன்னது · You said:
          </AppText>
          <AppText variant="small">“{memory.source_quote}”</AppText>
        </View>
      ) : null}

      {error ? <Notice tone="error">{error}</Notice> : null}

      {confirmDelete ? (
        <View style={styles.actions}>
          <AppText variant="label" color={p.danger}>
            நிரந்தரமாக நீக்கவா? Delete permanently?
          </AppText>
          <Button label="ஆம், நீக்கு · Yes, delete" variant="danger" busy={busy === 'delete'} onPress={() => run('delete', () => api.deleteMemory(memory.memory_id))} />
          <Button label="வேண்டாம் · Cancel" variant="secondary" onPress={() => setConfirmDelete(false)} />
        </View>
      ) : editing ? (
        <View style={styles.actions}>
          <Button
            label="சேமி · Save"
            busy={busy === 'save'}
            disabled={!title.trim() || !content.trim()}
            onPress={() => run('save', () => api.updateMemory(memory.memory_id, { title: title.trim(), content_ta: content.trim() }))}
          />
          <Button
            label="ரத்து · Cancel"
            variant="secondary"
            onPress={() => {
              setTitle(memory.title);
              setContent(memory.content_ta);
              setEditing(false);
            }}
          />
        </View>
      ) : (
        <View style={styles.actions}>
          {memory.status === 'pending_approval' ? (
            <Button label="✓ நினைவில் வை · Remember this" busy={busy === 'approve'} onPress={() => run('approve', () => api.approveMemory(memory.memory_id))} />
          ) : null}
          {memory.status === 'archived' ? (
            <Button
              label="மீண்டும் பயன்படுத்து · Restore"
              busy={busy === 'restore'}
              onPress={() => run('restore', () => api.updateMemory(memory.memory_id, { status: 'approved' }))}
            />
          ) : null}
          {memory.status !== 'archived' ? (
            <Button label="திருத்து · Edit" variant="secondary" onPress={() => setEditing(true)} />
          ) : null}
          {memory.status === 'approved' ? (
            <Button
              label="பயன்படுத்த வேண்டாம் · Stop using"
              variant="secondary"
              busy={busy === 'archive'}
              onPress={() => run('archive', () => api.updateMemory(memory.memory_id, { status: 'archived' }))}
            />
          ) : null}
          <Button
            label={memory.status === 'pending_approval' ? 'வேண்டாம் · Discard' : 'நீக்கு · Delete'}
            variant="danger"
            onPress={() => setConfirmDelete(true)}
          />
        </View>
      )}
    </Card>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { padding: 16, gap: 12, maxWidth: 800, width: '100%', alignSelf: 'center' },
  header: { gap: 10, marginBottom: 4 },
  tabs: { gap: 8 },
  card: { gap: 10 },
  quote: { borderLeftWidth: 4, paddingLeft: 10, gap: 2 },
  actions: { gap: 8 },
  input: { borderWidth: 2, borderRadius: 12, paddingHorizontal: 12, paddingVertical: 8 },
});
