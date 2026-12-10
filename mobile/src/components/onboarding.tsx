/**
 * First-run setup: name, dialect, language mix, and a plain statement of what
 * Sahaa is and how data is handled. Saved to the backend profile.
 */
import { useState } from 'react';
import { KeyboardAvoidingView, Platform, ScrollView, StyleSheet, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppText, Button, Card, Choice, Notice, usePalette } from '@/components/ui';
import { api, ApiError, type Dialect, type LanguageMix } from '@/lib/api';
import { useAppState } from '@/lib/app-state';
import { DIALECT_LABELS, LANGUAGE_LABELS } from '@/lib/labels';

export function Onboarding() {
  const { profile, setProfile, fontScale } = useAppState();
  const p = usePalette();
  const [name, setName] = useState(profile?.display_name ?? '');
  const [dialect, setDialect] = useState<Dialect>(profile?.preferred_dialect ?? 'standard');
  const [mix, setMix] = useState<LanguageMix>(profile?.language_mix ?? 'tanglish');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    const trimmed = name.trim();
    if (!trimmed) {
      setError('உங்கள் பெயரை உள்ளிடவும் · Please enter your name.');
      return;
    }
    setBusy(true);
    setError(null);
    try {
      if (!profile) {
        await api.bootstrap({ display_name: trimmed, preferred_dialect: dialect, language_mix: mix });
      }
      const updated = await api.updateMe({
        display_name: trimmed,
        preferred_dialect: dialect,
        language_mix: mix,
        onboarding_completed: true,
      });
      setProfile(updated);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <SafeAreaView style={[styles.fill, { backgroundColor: p.background }]}>
      <KeyboardAvoidingView style={styles.fill} behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          <AppText variant="title" accessibilityRole="header">
            வணக்கம்! நான் சகா.
          </AppText>
          <AppText>Hello! I&apos;m Sahaa — a Tamil-first companion to talk with about your day.</AppText>

          <Card>
            <AppText variant="label">சகா பற்றி · About Sahaa</AppText>
            <AppText variant="small">
              • சகா ஒரு AI. மனிதர் அல்ல. Sahaa is an AI, not a person, and does not replace family,
              friends or professional help.
            </AppText>
            <AppText variant="small">
              • நீங்கள் ஒப்புக்கொண்ட நினைவுகள் மட்டுமே சேமிக்கப்படும். Sahaa only remembers things you
              approve, and you can edit or delete them any time.
            </AppText>
            <AppText variant="small">
              • நீங்கள் &quot;பேசுங்கள்&quot; அழுத்தும்போது மட்டுமே மைக் பதிவு செய்யும். The microphone records only
              while you press Speak, never in the background. You see the text before anything is sent.
            </AppText>
          </Card>

          <View style={styles.section}>
            <AppText variant="heading" accessibilityRole="header">உங்கள் பெயர் · Your name</AppText>
            <TextInput
              value={name}
              onChangeText={setName}
              placeholder="பெயர் · Name"
              placeholderTextColor={p.textSecondary}
              accessibilityLabel="Your name"
              maxLength={50}
              autoComplete="name"
              style={[
                styles.input,
                { color: p.text, borderColor: p.border, fontSize: 20 * fontScale, minHeight: 56 * fontScale },
              ]}
            />
          </View>

          <View style={styles.section} accessibilityRole="radiogroup">
            <AppText variant="heading" accessibilityRole="header">வட்டார வழக்கு · Dialect</AppText>
            {(Object.keys(DIALECT_LABELS) as Dialect[]).map((key) => (
              <Choice key={key} label={DIALECT_LABELS[key]} selected={dialect === key} onPress={() => setDialect(key)} />
            ))}
          </View>

          <View style={styles.section} accessibilityRole="radiogroup">
            <AppText variant="heading" accessibilityRole="header">மொழி · Language</AppText>
            {(Object.keys(LANGUAGE_LABELS) as LanguageMix[]).map((key) => (
              <Choice key={key} label={LANGUAGE_LABELS[key]} selected={mix === key} onPress={() => setMix(key)} />
            ))}
          </View>

          {error ? <Notice tone="error">{error}</Notice> : null}
          <Button label="தொடங்கலாம் · Let's begin" onPress={submit} busy={busy} />
        </ScrollView>
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { padding: 20, gap: 20, maxWidth: 700, width: '100%', alignSelf: 'center' },
  section: { gap: 10 },
  input: { borderWidth: 2, borderRadius: 12, paddingHorizontal: 14 },
});
