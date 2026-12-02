# Sahaa (சகா) — System Architecture

**Document Status:** Baseline Specification (v1.1)  
**Documentation Reference Date:** December 2026  
**Verification Notice:** This document separates **officially documented** Google Cloud / Firebase / Expo capabilities from **locally tested** capabilities. **No live integration tests have been executed yet.**

---

## 1. Architectural Overview & Core Decisions

Sahaa is built as a **three-tier cloud-native voice companion** serving anyone seeking meaningful everyday interaction, with Tamil (`ta-IN` / Tanglish) as the initial language focus:

1. **Mobile Client (`mobile/`):** React Native + Expo (TypeScript) + NativeWind, compiled as an **Expo Development Build** (officially required for custom native real-time raw PCM audio streaming and Acoustic Echo Cancellation, which Expo Go does not support).
2. **Orchestration Backend (`backend/`):** Python 3.12 + FastAPI deployed on **Google Cloud Run** (`asia-south1` Mumbai), acting as the **authenticated WebSocket relay**, memory retrieval/extraction orchestrator, and family consent gatekeeper.
3. **AI & Data Platform (Google Cloud / Firebase):**
   - **Vertex AI Gemini Live API** (`LlmBidiService/BidiGenerateContent`) targeting **`gemini-3.8-live`** for native speech-to-speech conversation.
   - **Vertex AI Gemini & Embeddings** (`gemini-embedding-001` with Matryoshka dimension reduction) for asynchronous memory extraction and semantic indexing.
   - **Firebase Authentication** for Phone OTP / Google / Email sign-in.
   - **Cloud Firestore** for user profiles, consented memories (with native KNN vector search), sessions, and family consent/metadata.
   - **Cloud Storage for Firebase (GCS)** for encrypted family voice-note audio objects (recommended companion to Firestore because Firestore documents are capped at 1 MiB and unsuitable for binary audio).
   - **Expo Push Service** via Expo Notifications for family voice-note alerts and optional family-connection reminders.

---

## 2. Gemini Live Model & Regional Re-Evaluation (`gemini-3.8-live`)

### 2.1 Why `gemini-live-2.5-flash-native-audio` Was Replaced
- **Retirement Risk:** Official Google Cloud lifecycle notices schedule `gemini-live-2.5-flash-native-audio` for retirement/shutdown on **December 13, 2026**. Building a new long-term application on a retiring model would fail immediately post-sprint.
- **Successor Target:** **`gemini-3.8-live`** (GA September 24, 2026) is the current flagship real-time speech-to-speech model supporting native audio, affective dialog, barge-in, 128K (131,072) input tokens, and 64K (65,536) output tokens.

### 2.2 Regional Availability (`asia-south1` vs `global`) & Allowlist Caveats
Official Google Cloud documentation contains an important operational nuance that **cannot be assumed to work without a real test**:
1. Vertex AI model availability documentation lists `gemini-3.8-live` as supported in **`asia-south1`** (Mumbai), `us-central1`, multi-regions (`us`, `eu`), and **`global`** endpoints.
2. **However**, Vertex AI Gemini 3-series Live API documentation also warns that some Gemini 3.x Live routes/projects:
   - Require `location="global"` (`wss://aiplatform.googleapis.com/ws/google.cloud.aiplatform.v1.LlmBidiService/BidiGenerateContent` with model path `projects/{PROJECT_ID}/locations/global/publishers/google/models/gemini-3.8-live`) rather than regional endpoints; and/or
   - Require explicit **project allowlisting / Model Garden enablement**, failing otherwise with **WebSocket close code `1008`** (*"Publisher model was not found or your project does not have access to it"*).
3. **Architectural Decision:** `VERTEX_LIVE_LOCATION` is strictly configuration-driven (`asia-south1` as primary latency-optimized target, `global` as documented fallback). Day 1 smoke testing against our real GCP project will determine which location succeeds before backend relay coding begins.

### 2.3 SDK Configuration, Authentication & Audio Formats (Officially Documented)
- **Backend Relay Requirement (No Direct Mobile-to-Vertex):** Unlike the Gemini Developer API (`v1alpha` client ephemeral tokens), Vertex AI `LlmBidiService/BidiGenerateContent` authenticates exclusively via **Google Cloud IAM OAuth 2.0 Bearer tokens / Application Default Credentials (ADC)** (`https://www.googleapis.com/auth/cloud-platform`). FastAPI on Cloud Run acts as the secure WebSocket relay so no permanent cloud credentials ever touch the mobile app.
- **Python SDK (`google-genai`):**
  - Target Vertex AI using `genai.Client(vertexai=True, project=PROJECT_ID, location=VERTEX_LIVE_LOCATION)` (note: confirm exact installed SDK `vertexai=True` vs Agent Platform `enterprise=True` parameter behavior during Day 1 smoke test) and open sessions via `client.aio.live.connect(model="gemini-3.8-live", config=LiveConnectConfig(...))`.
- **Audio Specifications:**
  - **Input:** Raw 16-bit signed little-endian PCM, **16 kHz**, mono (`types.Blob(data=pcm_bytes, mime_type="audio/pcm;rate=16000")` via `send_realtime_input`).
  - **Output:** Raw 16-bit signed little-endian PCM, fixed at **24 kHz**, mono.
- **Session Resumption (`SessionResumptionConfig`):**
  - Underlying Vertex WebSocket connections reset approximately every **10 minutes** (preceded by a `go_away` event).
  - Configuring `session_resumption=types.SessionResumptionConfig(handle=saved_handle)` enables server-side state persistence (documented up to 24 hours). The backend receive loop must continue reading trailing events past `turn_complete` to capture and persist `live_session_resumption_update.new_handle` in Firestore before reconnecting.
- **Context Window Compression (`ContextWindowCompressionConfig`):**
  - Uncompressed audio-only live sessions hit context limits around **15 minutes** (~25 audio tokens/sec).
  - Configuring `context_window_compression=types.ContextWindowCompressionConfig(trigger_tokens=..., sliding_window=types.SlidingWindow())` trims older turns automatically so sessions can continue smoothly beyond 15 minutes.
- **Transcriptions:** `input_audio_transcription={}` and `output_audio_transcription={}` provide real-time text transcripts for optional accessible captions and post-session memory extraction.

---

## 3. High-Level System Architecture Diagram

```mermaid
flowchart TB
    subgraph Client["Mobile App (React Native + Expo Dev Build + TypeScript)"]
        UI["Accessibility-First UI\n(NativeWind: Talk, Memories, Family, Settings)"]
        AudioEngine["Native PCM Audio Engine\n16kHz Mic Capture (AEC) + 24kHz Playback Queue"]
        AuthClient["Firebase Auth SDK\n(Phone OTP / Google)"]
        PushClient["Expo Notifications Client"]
    end

    subgraph CloudRun["Google Cloud Run (asia-south1) — Python 3.12 / FastAPI"]
        AuthMW["Auth Middleware\n(Firebase ID Token Verification)"]
        WSRelay["Voice Session Relay\n(WS /api/v1/ws/voice/{session_id})"]
        PromptBuilder["Dialect, Pacing & Memory\nContext Assembler"]
        MemoryEngine["Async Memory Extractor &\nAnti-Hallucination Validator"]
        FamilySvc["Family Consent &\nVoice Note Service"]
        Notifier["Push Notification Dispatcher"]
    end

    subgraph GCP["Google Cloud & Firebase Services"]
        VertexLive["Vertex AI Gemini Live API (gemini-3.8-live)\nLlmBidiService / BidiGenerateContent\n(location: asia-south1 or global; 16kHz in / 24kHz out)"]
        VertexEmbed["Vertex AI Embeddings\n(gemini-embedding-001, 768-dim)"]
        VertexText["Vertex AI Gemini Flash\n(Structured Memory Extraction JSON)"]
        Firestore[("Cloud Firestore\nUsers, Memories + Vector Index,\nSessions, Family Consent")]
        GCS[("Cloud Storage (GCS)\nFamily Voice Note Audio")]
        FirebaseAuth["Firebase Authentication"]
    end

    ExpoPush["Expo Push Notification Service"]

    AuthClient <-->|Sign-In / ID Token| FirebaseAuth
    UI -->|REST HTTPS + Bearer Token| AuthMW
    AudioEngine <-->|Bidirectional WSS\n16kHz/24kHz PCM + JSON Control| WSRelay
    AuthMW --> FamilySvc
    AuthMW --> PromptBuilder

    WSRelay <-->|IAM/ADC WSS via google-genai SDK| VertexLive
    PromptBuilder -->|Embed Query| VertexEmbed
    PromptBuilder -->|find_nearest Cosine KNN| Firestore
    WSRelay -->|Transcripts on Turn/Session End| MemoryEngine
    MemoryEngine -->|Structured Extraction| VertexText
    MemoryEngine -->|Embed Candidate| VertexEmbed
    MemoryEngine -->|Write pending_approval| Firestore

    FamilySvc -->|Signed URLs & ACL| GCS
    FamilySvc -->|Consent & Metadata| Firestore
    FamilySvc --> Notifier
    Notifier --> ExpoPush
    ExpoPush --> PushClient
```

---

## 4. Component Responsibilities

### 4.1 Mobile Client (`mobile/`)
- **Voice Capture & Playback (`AudioEngine`):**
  - Captures mono **16-bit signed little-endian PCM, 16 kHz** microphone frames (20–100 ms chunks) with hardware **Acoustic Echo Cancellation (AEC)** enabled.
  - Buffers incoming **16-bit signed little-endian PCM, 24 kHz** chunks into a jitter-resilient playback queue.
  - Supports **barge-in**: flushes the local playback queue immediately upon receiving `assistant.interrupted`.
  - Applies user-selected **speech speed** (`0.75x`, `1.0x`, `1.25x`) via client-side playback controls paired with server-side qualitative pacing prompts (since `SpeechConfig` does not expose a native numeric `speaking_rate` field).
- **Accessibility-First UI (`NativeWind`):**
  - Large 48–64 dp controls, Tamil typography scaling, optional live captions, and a persistent microphone active/muted banner.
- **Reconnect Resilience:**
  - Exponential-backoff WebSocket reconnect using the persistent `session_id` if Cloud Run recycles or reaches its 60-minute max WebSocket timeout.

### 4.2 FastAPI Backend (`backend/`)
- **Auth & Ownership Gateway:** Verifies Firebase ID tokens via `firebase-admin` on every REST call and WebSocket `auth` handshake frame.
- **Voice Session Relay (`WSRelay`):**
  - Bridges mobile frames to `google-genai` `session.send_realtime_input(audio=types.Blob(data=..., mime_type="audio/pcm;rate=16000"))`.
  - Persists `live_session_resumption_update.new_handle` and reconnects transparently on `go_away` warnings.
  - Enables `ContextWindowCompressionConfig` to prevent 15-minute uncompressed audio token cutoffs.
- **Memory Orchestrator (`PromptBuilder` + `MemoryEngine`):**
  - Retrieves pinned memories + top-K `approved` memories via Firestore `find_nearest` (`COSINE`, 768-dim) before session start.
  - Runs post-session structured extraction requiring verbatim `source_quote` grounding and `extraction_confidence >= 0.70`, writing candidates as `pending_approval`.
- **Family Connection & Notification Service:**
  - Enforces strict privacy isolation: private conversations are never accessible to family endpoints.
  - Manages consent invites, permission flags, instant revocation, and 5-min PUT / 15-min GET GCS V4 signed URLs.

---

## 5. Critical Data Flows

### 5.1 Real-Time Voice Conversation, Barge-In & Session Resumption

```mermaid
sequenceDiagram
    autonumber
    actor User
    participant Mobile as Mobile App (Expo Dev Build)
    participant API as FastAPI Backend (Cloud Run)
    participant FS as Firestore + Vertex Embeddings
    participant Live as Vertex AI Gemini 3.8 Live

    User->>Mobile: Taps "Talk to Sahaa"
    Mobile->>API: POST /api/v1/sessions (Bearer Firebase ID Token)
    API->>FS: Load profile, dialect, pacing, pinned & approved memories
    FS-->>API: Approved memories + user preferences
    API-->>Mobile: 201 Created { session_id, ws_path }

    Mobile->>API: WSS Connect /api/v1/ws/voice/{session_id}
    Mobile->>API: Auth Frame { type: "auth", token: "<firebase_id_token>" }
    API->>API: Verify Firebase Token & Session Ownership
    API->>Live: client.aio.live.connect(model="gemini-3.8-live", SessionResumption + Compression)
    Live-->>API: Session Ready
    API-->>Mobile: { type: "session.ready", audio_in: "pcm16_16k", audio_out: "pcm16_24k" }

    par Bidirectional Audio Streaming
        User->>Mobile: Speaks (e.g., Tamil / Tanglish)
        Mobile->>API: Binary PCM 16kHz chunk
        API->>Live: send_realtime_input(Blob pcm;rate=16000)
        Live-->>API: input_audio_transcription
        API-->>Mobile: { type: "transcript.user", text: "..." }
        Live-->>API: Audio PCM 24kHz + output_audio_transcription + resumption handle updates
        API->>FS: Persist latest new_handle
        API-->>Mobile: Binary PCM 24kHz + { type: "transcript.assistant", text: "..." }
        Mobile->>User: Plays 24kHz audio (at user speech speed)
    and Barge-In (Interruption)
        User->>Mobile: Interrupts mid-sentence
        Mobile->>API: Continuous 16kHz PCM stream
        API->>Live: send_realtime_input(Blob pcm;rate=16000)
        Live-->>API: server_content.interrupted = true
        API-->>Mobile: { type: "assistant.interrupted" }
        Mobile->>Mobile: Immediately flush audio playback buffer
    end

    opt Vertex ~10-min Connection Reset (go_away)
        Live-->>API: go_away notice
        API->>Live: Reconnect with saved session_resumption handle (transparent to Mobile)
    end

    User->>Mobile: Taps "End"
    Mobile->>API: { type: "session.end" } & Close WS
    API->>API: Trigger Async Memory Extraction Job
```

### 5.2 Memory Extraction, Consent Approval & Retrieval Flow

```mermaid
flowchart LR
    T["Session Transcript\n(User + Sahaa turns)"] --> E["Memory Extraction\n(Vertex AI Gemini Flash\nJSON Structured Output)"]
    E --> V{"Grounding & Deduplication Check\n- Has verbatim source_quote?\n- Confidence >= 0.70?\n- Duplicate of existing memory?"}
    V -->|No / Low Confidence| Drop["Discard\n(Prevent False Memory)"]
    V -->|Duplicate / Update| Link["Link as candidate update\nto existing memory_id"]
    V -->|Yes / Novel| Embed["Generate 768-dim Vector\n(gemini-embedding-001)"]
    Link --> Embed
    Embed --> Store[("Save to Firestore\nstatus: pending_approval\n+ source_quote")]
    Store --> Review["User Reviews in Memories Tab\n(Approve / Edit / Delete)"]
    Review -->|Approve or Edit| Active[("status: approved\n(Re-embed if edited)\nEligible for Future Retrieval")]
    Review -->|Delete| Purged["Hard Deleted\nfrom Firestore"]

    NewSession["Next Voice Session Starts"] --> QueryEmbed["Embed Conversation Topic\nor Recent Context"]
    QueryEmbed --> KNN["Firestore find_nearest()\nWHERE status == 'approved'\nCOSINE Top-K + Pinned"]
    KNN --> Active
    KNN --> Inject["Inject into Gemini 3.8 Live\nSystem Instructions"]
```

### 5.3 Family Connection, Privacy Firewall & Voice Note Flow

```mermaid
sequenceDiagram
    autonumber
    actor UserA as User A (Any User)
    actor UserB as User B (Consenting Family Member)
    participant AppA as Mobile App A
    participant AppB as Mobile App B
    participant API as FastAPI Backend
    participant FS as Firestore
    participant GCS as Cloud Storage (GCS)
    participant Push as Expo Push

    Note over UserA,FS: Private Sahaa conversations remain strictly in users/{uid}/conversations — NEVER accessible to Family APIs.

    UserA->>AppA: Taps "Invite Family"
    AppA->>API: POST /api/v1/family/invites { proposed_relationship: "Sister" }
    API->>FS: Create family_invites/{code} (TTL 48h)
    API-->>AppA: Invite Code (e.g., "SAHAA-7K4M") + Deep Link
    UserA-->>UserB: Shares code out-of-band

    UserB->>AppB: Enters code "SAHAA-7K4M"
    AppB->>API: POST /api/v1/family/invites/SAHAA-7K4M/accept
    API->>FS: Create family_connections/{id} (status: accepted, granular permissions)
    API->>Push: Notify User A ("Priya joined your Family circle")

    UserB->>AppB: Records 20s voice note
    AppB->>API: POST /api/v1/family/messages/upload-url { connection_id, mime_type }
    API->>FS: Verify connection == accepted & can_send_voice_notes == true
    API-->>AppB: Signed GCS PUT URL (5-min expiry)
    AppB->>GCS: Upload encrypted audio file directly via Signed URL
    AppB->>API: POST /api/v1/family/messages { connection_id, gcs_object_path, duration_sec }
    API->>FS: Write family_voice_messages/{msg_id}
    API->>Push: Send notification to User A ("New voice note from Priya")
```

---

## 6. Security, Privacy & Transport Guarantees

1. **Zero Permanent Credentials on Client:** Only non-secret Firebase client identifiers (`apiKey`, `projectId`, `appId`) live in the mobile app. All Vertex AI, GCS signing, and admin operations run on Cloud Run under IAM least privilege.
2. **Firestore Security Rules Lockdown:** Client direct writes are blocked (`allow write: if false`). All mutations and cross-user reads flow through FastAPI.
3. **WebSocket Auth Hygiene:** Firebase ID tokens are sent in the first WebSocket `auth` frame, never in URL query strings.
4. **Cloud Run Timeout & Multi-Instance State:** Cloud Run services are configured with `--timeout=3600` (60-min max). `session_id` and `resumption_handle` live in Firestore so reconnections succeed across container restarts or instance shifts.

---

## 7. Capability Status Matrix: Documented vs. Locally Tested vs. Planned

| Capability | Officially Documented? | Locally Tested? | Current Implementation Status |
| :--- | :--- | :--- | :--- |
| `gemini-3.8-live` GA specs, 16 kHz in / 24 kHz out PCM, `SessionResumptionConfig`, `ContextWindowCompressionConfig` | **Yes** | **No** (not yet run) | Planned — Day 1 Python spike required |
| `gemini-3.8-live` access in `asia-south1` vs `global` (and `1008` allowlist check) | **Yes** (with `global` / allowlist caveat) | **No** (not yet run) | Requires Day 1 verification against project |
| `google-genai` SDK IAM/ADC WebSocket connect (`vertexai=True` vs `enterprise=True`) | **Yes** | **No** (not yet run) | Requires Day 1 SDK version check |
| `gemini-embedding-001` (`output_dimensionality=768`) + Firestore `find_nearest` | **Yes** (2,048 max dim cap) | **No** (not yet run) | Planned — Day 1/2 retrieval test |
| Cloud Run WebSocket `--timeout=3600` | **Yes** | **No** (not yet deployed) | Planned — Day 7 deploy verification |
| Expo Dev Build 16 kHz / 24 kHz PCM + hardware AEC + playback speed (`0.75x`–`1.25x`) | **Yes** (ecosystem native modules) | **No** (no mobile build yet) | Planned — Day 1 physical Android spike |
| Tamil dialect quality (Coimbatore, Tirunelveli, Chennai) | **No** (Tamil supported broadly; dialect nuance unverified) | **No** | Planned — Day 3 & Day 7 human + automated eval |
