import type { Dialect, LanguageMix, MemoryCategory } from '@/lib/api';

export const DIALECT_LABELS: Record<Dialect, string> = {
  standard: 'பொதுத் தமிழ் · Standard Tamil',
  chennai: 'சென்னைத் தமிழ் · Chennai',
  coimbatore: 'கொங்குத் தமிழ் · Coimbatore (Kongu)',
  tirunelveli: 'நெல்லைத் தமிழ் · Tirunelveli',
};

export const LANGUAGE_LABELS: Record<LanguageMix, string> = {
  tanglish: 'தமிழ் + English கலந்து · Tanglish',
  tamil_primary: 'பெரும்பாலும் தமிழ் · Mostly Tamil',
  tamil_pure: 'தூய தமிழ் · Pure Tamil',
};

export const CATEGORY_LABELS: Record<MemoryCategory, string> = {
  story: 'நினைவுக் கதை · Story',
  interest: 'விருப்பம் · Interest',
  person: 'நபர் · Person',
  routine: 'வழக்கம் · Routine',
  preference: 'விருப்பத் தேர்வு · Preference',
  ongoing_thread: 'தொடரும் விஷயம் · Ongoing',
};
