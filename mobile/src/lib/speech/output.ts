/**
 * Text-to-speech output. The interface lets a server-side Tamil voice be
 * added later without changing the screens. Today's implementation uses the
 * device's own speech engine (expo-speech): free, offline, no account.
 * Whether a Tamil voice exists depends on the phone/browser; we check and say so.
 */
import * as Speech from 'expo-speech';

export interface SpeakOptions {
  /** 0.75–1.25, from the user's speech-speed setting. */
  rate: number;
  onDone?: () => void;
}

export interface SpeechOutput {
  readonly name: string;
  /** True if a voice for the language is installed (best effort; some platforms report none until first use). */
  hasVoiceFor(languagePrefix: string): Promise<boolean>;
  speak(text: string, options: SpeakOptions): void;
  stop(): Promise<void>;
}

const TAMIL = 'ta';

/** Pick ta-IN when the text contains Tamil script, otherwise Indian English. */
export function languageForText(text: string): string {
  return /[஀-௿]/.test(text) ? 'ta-IN' : 'en-IN';
}


export const deviceSpeech: SpeechOutput = {
  name: 'device',
  async hasVoiceFor(languagePrefix = TAMIL) {
    try {
      const voices = await Speech.getAvailableVoicesAsync();
      return voices.some((v) => v.language.toLowerCase().startsWith(languagePrefix));
    } catch {
      return false;
    }
  },
  speak(text, { rate, onDone }) {
    Speech.stop();
    // Read the full text, including any "development stub - not AI" label:
    // a listener must hear it too.
    const spoken = text.trim();
    if (!spoken) {
      onDone?.();
      return;
    }
    Speech.speak(spoken, {
      language: languageForText(spoken),
      rate,
      onDone,
      onStopped: onDone,
      onError: () => onDone?.(),
    });
  },
  stop: () => Speech.stop(),
};
