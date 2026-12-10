/**
 * Typed client for the Sahaa backend (`backend/README.md` is the contract).
 *
 * DEVELOPMENT AUTH ONLY: identifies the user with the `X-Dev-User-Id` header.
 * Firebase Auth replaces this before any real users or deployment.
 */
import Constants from 'expo-constants';
import { Platform } from 'react-native';

/** Port of the development backend (`backend/scripts/run_dev.ps1`). */
export const API_PORT = process.env.EXPO_PUBLIC_API_PORT || '8001';

function defaultBaseUrl(): string {
  if (Platform.OS === 'web') return `http://localhost:${API_PORT}`;
  // In development, Expo Go loaded this app from the computer's dev server, so the
  // backend is on the same computer: reuse that host (e.g. 192.168.1.5:8090).
  const devHost = Constants.expoConfig?.hostUri?.split(':')[0];
  if (devHost) return `http://${devHost}:${API_PORT}`;
  // Android emulators reach the host machine at 10.0.2.2.
  return Platform.OS === 'android' ? `http://10.0.2.2:${API_PORT}` : `http://localhost:${API_PORT}`;
}

/** EXPO_PUBLIC_API_BASE_URL overrides the derived address. */
export const API_BASE_URL = (process.env.EXPO_PUBLIC_API_BASE_URL || defaultBaseUrl()).replace(/\/$/, '');
export const DEV_USER_ID = process.env.EXPO_PUBLIC_DEV_USER_ID || 'demo_user';

export type Dialect = 'coimbatore' | 'tirunelveli' | 'chennai' | 'standard';
export type LanguageMix = 'tamil_primary' | 'tanglish' | 'tamil_pure';
export type MemoryStatus = 'pending_approval' | 'approved' | 'archived';
export type MemoryCategory = 'story' | 'interest' | 'person' | 'routine' | 'preference' | 'ongoing_thread';

export interface UserProfile {
  uid: string;
  display_name: string;
  preferred_dialect: Dialect;
  language_mix: LanguageMix;
  speech_speed: number;
  accessibility: { font_scale: number; high_contrast: boolean; show_live_captions: boolean; haptic_feedback: boolean };
  privacy: { save_transcripts: boolean; memory_approval_mode: string };
  onboarding_completed: boolean;
}

export interface ProfileUpdate {
  display_name?: string;
  preferred_dialect?: Dialect;
  language_mix?: LanguageMix;
  speech_speed?: number;
  onboarding_completed?: boolean;
  accessibility?: Partial<UserProfile['accessibility']>;
  privacy?: Partial<Pick<UserProfile['privacy'], 'save_transcripts'>>;
}

export interface Memory {
  memory_id: string;
  status: MemoryStatus;
  category: MemoryCategory;
  title: string;
  content_ta: string;
  content_en: string | null;
  tags: string[];
  is_pinned: boolean;
  source_session_id: string | null;
  source_quote: string | null;
  extraction_confidence: number | null;
  supersedes_memory_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  session_id: string;
  status: 'active' | 'ended';
  provider: string;
  model: string | null;
  injected_memory_ids: string[];
  turn_count: number;
  extraction_status: 'not_started' | 'completed' | 'skipped' | 'failed' | 'simulated';
  transcript_saved: boolean;
  started_at: string;
  ended_at: string | null;
  updated_at: string;
}

export type InputMode = 'text' | 'voice';

export interface Turn {
  turn_id: string;
  seq: number;
  role: 'user' | 'assistant';
  text: string;
  safety_flag: string | null;
  input_mode: InputMode;
  created_at: string;
}

export interface SpeechCapabilities {
  speech_to_text: {
    available: boolean;
    provider: string;
    model: string | null;
    accepted_types: string[];
    max_audio_bytes: number;
    max_recording_seconds: number;
  };
  text_to_speech: { server_available: boolean; note: string };
}

export interface Transcription {
  text: string;
  provider: string;
  model: string | null;
  language_hint: string;
  stored: false;
}

export interface SafetyResource {
  name: string;
  phone: string;
  description: string;
}

export interface MessageResponse {
  conversation: Conversation;
  user_turn: Turn;
  assistant_turn: Turn;
  safety_resources: SafetyResource[];
  is_stub_reply: boolean;
}

/** Tag the backend puts on development-only simulated suggestions (not AI). */
export const DEV_SIMULATED_TAG = 'dev_simulated';

export const isSimulatedMemory = (memory: Memory) => memory.tags.includes(DEV_SIMULATED_TAG);

export class ApiError extends Error {
  constructor(
    public status: number,
    public code: string,
    message: string,
    public retryable = false,
  ) {
    super(message);
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}/api/v1${path}`, {
      method,
      headers: {
        'X-Dev-User-Id': DEV_USER_ID,
        ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
    });
  } catch {
    throw new ApiError(0, 'NETWORK_ERROR', `Cannot reach the Sahaa server at ${API_BASE_URL}.`, true);
  }
  return parseResponse<T>(response);
}

/** Abort-aware upload of raw audio bytes (see `lib/voice/audio-file.ts`). */
export type AudioUpload = (
  url: string,
  init: { headers: Record<string, string>; signal?: AbortSignal },
) => Promise<Response>;

async function parseResponse<T>(response: Response): Promise<T> {
  if (response.status === 204) return undefined as T;
  let data: any = null;
  try {
    data = await response.json();
  } catch {
    // fall through with null body
  }
  if (!response.ok) {
    const error = data?.error ?? {};
    throw new ApiError(
      response.status,
      error.code ?? 'HTTP_ERROR',
      error.message ?? `Request failed (HTTP ${response.status}).`,
      Boolean(error.details?.retryable),
    );
  }
  return data as T;
}

export const api = {
  getMe: () => request<UserProfile>('GET', '/users/me'),
  bootstrap: (body: { display_name: string; preferred_dialect: Dialect; language_mix: LanguageMix }) =>
    request<UserProfile>('POST', '/users/bootstrap', body),
  updateMe: (body: ProfileUpdate) => request<UserProfile>('PATCH', '/users/me', body),

  startConversation: () => request<Conversation>('POST', '/conversations'),
  sendMessage: (sessionId: string, text: string, inputMode: InputMode = 'text') =>
    request<MessageResponse>('POST', `/conversations/${sessionId}/messages`, { text, input_mode: inputMode }),
  getSpeechCapabilities: () => request<SpeechCapabilities>('GET', '/speech/capabilities'),
  /**
   * Upload a recording for transcription. Nothing is stored by the server; the
   * returned text must be reviewed by the user and then sent with sendMessage.
   */
  transcribe: async (sessionId: string, mimeType: string, upload: AudioUpload, signal?: AbortSignal) => {
    let response: Response;
    try {
      response = await upload(`${API_BASE_URL}/api/v1/conversations/${sessionId}/transcriptions`, {
        headers: { 'X-Dev-User-Id': DEV_USER_ID, 'Content-Type': mimeType },
        signal,
      });
    } catch {
      if (signal?.aborted) throw new ApiError(0, 'CANCELLED', 'Cancelled.');
      throw new ApiError(0, 'NETWORK_ERROR', `Cannot reach the Sahaa server at ${API_BASE_URL}.`, true);
    }
    return parseResponse<Transcription>(response);
  },
  endConversation: (sessionId: string) =>
    request<{ conversation: Conversation; candidate_memory_ids: string[] }>(
      'POST',
      `/conversations/${sessionId}/end`,
    ),
  listConversations: (offset = 0) =>
    request<{ items: Conversation[]; total: number; next_offset: number | null }>(
      'GET',
      `/conversations?limit=20&offset=${offset}`,
    ),
  getConversation: (sessionId: string) =>
    request<{ conversation: Conversation; turns: Turn[] }>('GET', `/conversations/${sessionId}`),
  deleteConversation: (sessionId: string) => request<void>('DELETE', `/conversations/${sessionId}`),

  listMemories: (status: MemoryStatus) =>
    request<{ items: Memory[]; total: number }>('GET', `/memories?status=${status}&limit=50`),
  approveMemory: (id: string) => request<Memory>('POST', `/memories/${id}/approve`),
  updateMemory: (id: string, body: Partial<Pick<Memory, 'title' | 'content_ta' | 'status' | 'is_pinned'>>) =>
    request<Memory>('PATCH', `/memories/${id}`, body),
  deleteMemory: (id: string) => request<void>('DELETE', `/memories/${id}`),
};
