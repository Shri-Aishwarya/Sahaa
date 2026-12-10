/**
 * Settings: language and dialect, text size, and transcript privacy.
 * Each change is saved to the backend profile immediately.
 */
import { useEffect, useState } from 'react';
import { ScrollView, StyleSheet, Switch, TextInput, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';

import { AppText, Button, Card, Choice, Notice, usePalette } from '@/components/ui';
import { API_BASE_URL, ApiError, DEV_USER_ID, type Dialect, type LanguageMix, type ProfileUpdate } from '@/lib/api';
import { useAppState } from '@/lib/app-state';
import { DIALECT_LABELS, LANGUAGE_LABELS } from '@/lib/labels';
import { deviceSpeech } from '@/lib/speech/output';

const SPEECH_SPEEDS: { value: number; label: string }[] = [
  { value: 0.75, label: 'மெதுவாக · Slow' },
  { value: 1, label: 'சாதாரணம் · Normal' },
  { value: 1.25, label: 'வேகமாக · Fast' },
];

const VOICE_SAMPLE = 'வணக்கம்! நான் சகா. இது என் குரல் மாதிரி.';

const FONT_SCALES: { value: number; label: string }[] = [
  { value: 1, label: 'சாதாரணம் · Normal' },
  { value: 1.25, label: 'பெரியது · Large' },
  { value: 1.5, label: 'மிகப் பெரியது · Extra large' },
];

export default function SettingsScreen() {
  const p = usePalette();
  const { profile, updateProfile, fontScale } = useAppState();
  const [name, setName] = useState(profile?.display_name ?? '');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tamilVoice, setTamilVoice] = useState<boolean | null>(null);

  useEffect(() => {
    deviceSpeech.hasVoiceFor('ta').then(setTamilVoice);
  }, []);

  if (!profile) return null;

  async function save(update: ProfileUpdate) {
    setSaving(true);
    setError(null);
    try {
      await updateProfile(update);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <SafeAreaView style={[styles.fill, { backgroundColor: p.background }]} edges={['top', 'left', 'right']}>
      <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
        <AppText variant="heading" accessibilityRole="header">
          அமைப்புகள் · Settings
        </AppText>
        {error ? <Notice tone="error">{error}</Notice> : null}

        <View style={styles.section}>
          <AppText variant="label" accessibilityRole="header">பெயர் · Name</AppText>
          <TextInput
            value={name}
            onChangeText={setName}
            maxLength={50}
            accessibilityLabel="Your name"
            style={[styles.input, { color: p.text, borderColor: p.border, fontSize: 18 * fontScale }]}
          />
          <Button
            label="பெயரைச் சேமி · Save name"
            variant="secondary"
            busy={saving}
            disabled={!name.trim() || name.trim() === profile.display_name}
            onPress={() => save({ display_name: name.trim() })}
          />
        </View>

        <View style={styles.section} accessibilityRole="radiogroup">
          <AppText variant="label" accessibilityRole="header">மொழி · Language</AppText>
          {(Object.keys(LANGUAGE_LABELS) as LanguageMix[]).map((key) => (
            <Choice key={key} label={LANGUAGE_LABELS[key]} selected={profile.language_mix === key} onPress={() => save({ language_mix: key })} />
          ))}
        </View>

        <View style={styles.section} accessibilityRole="radiogroup">
          <AppText variant="label" accessibilityRole="header">வட்டார வழக்கு · Dialect</AppText>
          {(Object.keys(DIALECT_LABELS) as Dialect[]).map((key) => (
            <Choice key={key} label={DIALECT_LABELS[key]} selected={profile.preferred_dialect === key} onPress={() => save({ preferred_dialect: key })} />
          ))}
        </View>

        <View style={styles.section} accessibilityRole="radiogroup">
          <AppText variant="label" accessibilityRole="header">பேச்சு வேகம் · Speech speed</AppText>
          <AppText variant="small" color={p.textSecondary}>
            {tamilVoice === false
              ? 'இந்தச் சாதனத்தில் தமிழ் குரல் கிடைக்கவில்லை. No Tamil voice was found on this device; replies may be read with another voice or not at all. On Android, install Tamil in the phone’s text-to-speech settings.'
              : 'சகாவின் பதில்களை உங்கள் சாதனத்தின் குரல் வாசிக்கும். Replies are read aloud by your device’s own voice.'}
          </AppText>
          {SPEECH_SPEEDS.map((s) => (
            <Choice
              key={s.value}
              label={s.label}
              selected={profile.speech_speed === s.value}
              onPress={() => save({ speech_speed: s.value })}
            />
          ))}
          <Button
            label="🔊 குரலைச் சோதி · Test voice"
            variant="secondary"
            onPress={() => deviceSpeech.speak(VOICE_SAMPLE, { rate: profile.speech_speed })}
          />
        </View>

        <View style={styles.section} accessibilityRole="radiogroup">
          <AppText variant="label" accessibilityRole="header">எழுத்து அளவு · Text size</AppText>
          {FONT_SCALES.map((s) => (
            <Choice
              key={s.value}
              label={s.label}
              selected={profile.accessibility.font_scale === s.value}
              onPress={() => save({ accessibility: { font_scale: s.value } })}
            />
          ))}
        </View>

        <Card>
          <View style={styles.switchRow}>
            <View style={styles.grow}>
              <AppText variant="label">உரையாடல்களைச் சேமி · Keep conversation text</AppText>
              <AppText variant="small" color={p.textSecondary}>
                அணைத்தால், உரையாடல் முடிந்ததும் அதன் எழுத்துகள் நீக்கப்படும். When off, the text of each
                conversation is deleted when it ends. Suggested memories keep only the short sentence they
                came from, for you to review.
              </AppText>
            </View>
            <Switch
              accessibilityLabel="Keep conversation text"
              value={profile.privacy.save_transcripts}
              disabled={saving}
              onValueChange={(value) => save({ privacy: { save_transcripts: value } })}
            />
          </View>
        </Card>

        <Card>
          <AppText variant="label">இந்த பதிப்பு பற்றி · About this version</AppText>
          <AppText variant="small">
            Development build. Voice input records only while you press Speak; turning speech into text
            needs a speech-recognition service on the server. Sign-in is a development placeholder — not
            secure for real personal data yet.
          </AppText>
          <AppText variant="small" color={p.textSecondary}>
            Server: {API_BASE_URL} · Dev user: {DEV_USER_ID}
          </AppText>
        </Card>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  fill: { flex: 1 },
  content: { padding: 16, gap: 20, maxWidth: 800, width: '100%', alignSelf: 'center' },
  section: { gap: 10 },
  input: { borderWidth: 2, borderRadius: 12, paddingHorizontal: 12, minHeight: 52 },
  switchRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  grow: { flex: 1, gap: 4 },
});
