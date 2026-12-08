# Sahaa (சகா) — Development Roadmap, Deployment & Evaluation Plan

**Document Status:** Baseline Specification (v1.1)  
**Sprint Window:** 7-Day Intensive Initial Build (All 4 Pillars Retained)  
**Target Environment:** Google Cloud Run (`asia-south1`) + Firebase + Expo Development Build (Android primary, iOS ready)

---

## 1. Implementation & Verification Status Matrix

To avoid conflating documentation with tested software, capabilities are separated into four explicit categories:

| Category | Definition | Current Scope |
| :--- | :--- | :--- |
| **Implemented (Code)** | Application code written in `backend/`, `mobile/`, or `evaluation/` | *Status as of 2026-12-08.* **Backend (local only):** FastAPI user-profile API and memory lifecycle API (candidates, manual memories, approve, edit, pin, archive/restore, delete, batch review, approved-only context) on SQLite or in-memory storage, with **development-only** `X-Dev-User-Id` auth. **Mobile:** Expo scaffold with one static Home screen; not connected to the backend. **Not implemented:** Gemini/Vertex AI, voice, sessions/transcripts, Firebase Auth, Firestore, embeddings, family features, notifications, deployment, `evaluation/`. See `backend/README.md` and `CURRENT_STATUS.md`. |
| **Locally Tested & Verified** | Executed against real local hardware, emulator, or live GCP project with observed passing output | *Status as of 2026-12-08.* **Backend automated tests only:** the pytest suite (`backend/tests/`) runs locally against temporary SQLite and in-memory databases. **Nothing else** has been tested: no mobile build or device test, no cloud resource, no model call. |
| **Officially Documented (Unverified Against Project)** | Confirmed in current official vendor docs, pending empirical verification in our GCP project & physical device | 1. `gemini-3.8-live` (GA Sept 24, 2026) replacing retiring `gemini-live-2.5-flash-native-audio` (retiring Dec 13, 2026)<br>2. `gemini-3.8-live` `asia-south1` vs `global` routing & potential project allowlist / `1008` error behavior<br>3. `google-genai` SDK IAM/ADC WebSocket (`BidiGenerateContent`), `16 kHz` in / `24 kHz` out PCM, `SessionResumptionConfig`, `ContextWindowCompressionConfig`<br>4. `gemini-embedding-001` (`768` dim) + Firestore `find_nearest` (2,048 max dim)<br>5. Cloud Run `--timeout=3600` WebSocket cap<br>6. Expo Development Build requirement for real-time PCM streaming |
| **Planned (7-Day Sprint)** | Scheduled engineering & evaluation deliverables | All backend, mobile, memory, family, notification, deployment, and dialect evaluation tasks below |

---

## 2. Deployment Architecture

```mermaid
flowchart LR
    Dev["Git Repository\n(backend/, mobile/, evaluation/, docs/)"] -->|"Docker Build\n(Cloud Build)"| AR["Google Artifact Registry"]
    AR -->|"Deploy (--timeout=3600,\n--min-instances=1 for demo)"| CR["Google Cloud Run\nFastAPI + Python 3.12\n(asia-south1)"]
    CR -->|"Workload Identity\n(Service Account IAM)"| VAI["Vertex AI\ngemini-3.8-live (asia-south1 or global)\n+ Embeddings + Flash"]
    CR -->|"Firebase Admin SDK"| FB["Firebase Auth + Firestore\n+ Cloud Storage (GCS)"]

    Dev -->|"EAS Build / expo run:android"| APK["Expo Dev Client / APK\n(Physical Device)"]
    APK -->|"Firebase SDK"| FBAuth["Firebase Auth"]
    APK -->|"HTTPS + WSS"| CR
    CR -->|"Expo Push API"| ExpoPush["Expo Push Service"] --> APK
```

### Cloud Run Configuration Decisions
- **Region:** `asia-south1` (Mumbai) to minimize mobile-to-backend WebSocket latency and colocate with Firestore and GCS.
- **Timeout:** `--timeout=3600` (maximum allowed 60-minute WebSocket lifetime on Cloud Run; default 300s is too short for companion conversations).
- **Concurrency & Scaling:** `--concurrency=40`, `--cpu=2 --memory=1Gi`, `--min-instances=1` during active evaluation/demo to prevent cold-start WebSocket delays.
- **IAM Least Privilege:** Dedicated service account (`sahaa-backend-sa`) with `roles/aiplatform.user`, `roles/datastore.user`, `roles/storage.objectAdmin` (scoped to `sahaa-media` bucket), and `roles/iam.serviceAccountTokenCreator` (for V4 GCS signed URLs).

---

## 3. Seven-Day Intensive Sprint Plan

Because all four pillars are non-negotiable, work is split into **three parallel tracks** (Backend & AI, Mobile & Accessibility, Tamil Evaluation & Infra) with strict daily verification gates.

```mermaid
gantt
    title Sahaa 7-Day Sprint Schedule
    dateFormat  YYYY-MM-DD
    axisFormat  Day %d

    section Day 1-2: Core Spikes & Auth
    GCP/Firebase/GCS & Firestore Index Setup      :d1a, 2026-12-02, 1d
    Gemini 3.8 Live Spike (asia-south1 vs global) :d1b, 2026-12-02, 1d
    Expo Dev Build + PCM Audio + AEC Spike        :d1c, 2026-12-02, 2d
    FastAPI Scaffold + Firebase Auth Middleware   :d2a, 2026-12-03, 1d

    section Day 3-4: Voice + Memory Core
    WS Voice Relay + Resumption & Compression     :d3a, 2026-12-04, 1d
    Tamil Dialect Prompts (CBE/TVL/CHN)           :d3b, 2026-12-04, 1d
    Memory Extractor + 768d Vector Retrieval      :d4a, 2026-12-05, 1d
    Talk UI + Accessibility Controls + Speed      :d4b, 2026-12-05, 1d

    section Day 5-6: Memory Vault & Family
    Memories Tab (Approve/Edit/Delete UI)         :d5a, 2026-12-06, 1d
    Family Consent + Signed URL Voice Notes       :d5b, 2026-12-06, 1d
    Family Tab UI + Expo Push + Reminders         :d6a, 2026-12-07, 1d
    Safety Guardrails & Helpline Flows            :d6b, 2026-12-07, 1d

    section Day 7: E2E Eval & Hardening
    3-Dialect Evaluation Suite & Memory Audit     :d7a, 2026-12-08, 1d
    Cloud Run Prod Deploy + Smoke Tests           :d7b, 2026-12-08, 1d
```

### Day-by-Day Execution Breakdown & Parallelization

#### **Day 1 — Infrastructure & High-Risk Technical Spikes (Critical Path)**
- **Track A (Infra & Vertex Live Spike):**
  - Provision GCP project, enable Vertex AI + Firestore + GCS APIs, create `sahaa-backend-sa`, deploy composite Firestore vector index (`768` dim).
  - Run a standalone Python `google-genai` verification script testing **`gemini-3.8-live`**:
    1. Test `location="asia-south1"` first; if `BidiGenerateContent` fails with `1008` (model/location access error), test `location="global"` and confirm project allowlist/Model Garden status.
    2. Verify exact `google-genai` client initialization (`vertexai=True` vs `enterprise=True` on installed SDK), `types.Blob(data=..., mime_type="audio/pcm;rate=16000")` input, `24 kHz` PCM output, `input_audio_transcription` / `output_audio_transcription`, `SessionResumptionConfig`, and `ContextWindowCompressionConfig`.
- **Track B (Mobile Spike — Parallel):** Initialize Expo TypeScript + NativeWind project (`mobile/`), build an **Expo Development Client** (`npx expo run:android`), and verify raw **16 kHz PCM mic capture + 24 kHz PCM playback** with hardware AEC on a physical device.
- **Exit Gate:** Confirmed working `gemini-3.8-live` Tamil audio response + resolved Vertex `location` (`asia-south1` or `global`) in Python AND echo-free PCM loopback on Android. *(If `expo-audio-stream` has AEC/playback jitter issues, Day 2 pivots immediately to a minimal custom Android `AudioRecord`/`AudioTrack` Expo native module).*

#### **Day 2 — Auth, Profiles & Backend Skeleton**
- **Track A (Backend):** FastAPI structure, `firebase-admin` token verification middleware, `users/bootstrap`, `GET/PATCH/DELETE /users/me`, `push-tokens` endpoints, structured logging, error envelope.
- **Track B (Mobile):** Firebase Phone OTP / Google auth flow, inclusive onboarding screen (initial language `ta-IN`, preferred dialect: Coimbatore / Tirunelveli / Chennai / Standard, accessibility text size & speech speed selector), secure token injection into API client.
- **Track C (Evaluation Prep — Parallel):** Author Tamil prompt templates and 15-turn evaluation scripts covering Coimbatore, Tirunelveli, and Chennai dialects + Tanglish code-switching.

#### **Day 3 — End-to-End Bidirectional Voice Relay (Pillar 1 + Pillar 4)**
- **Track A (Backend):** `POST /sessions`, `WS /ws/voice/{session_id}` (first-frame auth), bidirectional `mobile_to_vertex` / `vertex_to_mobile` streaming, barge-in (`assistant.interrupted`), `live_session_resumption_update` persistence + `go_away` transparent reconnect, and `ContextWindowCompressionConfig`.
- **Track B (Mobile):** **Talk (பேசு)** screen with large 64+ dp voice control, persistent "Mic Active / Listening" privacy indicator, live Tamil/Tanglish optional captions, instant barge-in queue flush, and speech speed selector (`0.75x`–`1.25x`).

#### **Day 4 — Personal Memory Pipeline (Pillar 2)**
- **Track A (Backend):**
  - Pre-session retrieval: `gemini-embedding-001` (`768` dim) + Firestore `find_nearest(COSINE)` filtered by `status == "approved"` + pinned memories.
  - Post-session async extractor: Vertex AI Gemini Flash structured JSON extraction enforcing `source_quote` grounding and `extraction_confidence >= 0.70`, writing `pending_approval` candidates.
  - Full `/api/v1/memories` CRUD + `/batch-review` endpoints (re-embedding on edit, hard delete on purge).
- **Track B (Mobile):** **Memories (நினைவுகள்)** tab groundwork — pending candidate review cards showing *"Why Sahaa remembered this"* (`source_quote`) with one-tap Approve / Edit / Delete.

#### **Day 5 — Memory UX Polish & Family Consent Backend (Pillar 2 + Pillar 3)**
- **Track A (Backend):** `family/invites`, `family/invites/{code}/accept`, `family/connections` (update permissions / instant revoke), `family/messages/upload-url` (GCS 5-min signed PUT URL), `family/messages` (commit + 15-min signed GET URL), `family/reminders`.
- **Track B (Mobile):** Complete **Memories** tab (category filters, pin toggle, manual "Add a Memory", full edit/delete) and start **Family (குடும்பம்)** tab (invite generator, enter invite code screen, active family list).

#### **Day 6 — Family Voice Notes, Notifications & Safety Guardrails (Pillar 3 + Pillar 4)**
- **Track A (Backend):** Expo Push Notification dispatcher for new family voice notes and scheduled/on-demand family connection reminders; distress/safety prompt guardrail emitting `safety.helpline` event without breaking privacy.
- **Track B (Mobile):** Record & play family voice notes (up to 3 min), explicitly share a Memory card as a `shared_story`, configure family reminders, **Settings (அமைப்புகள்)** screen (dialect, speech speed, font scale, high contrast, transcript toggle, account deletion).

#### **Day 7 — Dialect Evaluation, Security Audit & Cloud Run Production Deploy**
- **Track A (Infra & Security):** Deploy FastAPI container to Cloud Run (`--timeout=3600`), run end-to-end smoke tests, verify Firestore rules block direct client writes, verify zero private conversation leakage in family endpoints.
- **Track C (Evaluation):** Execute automated & human-in-the-loop test suites in `evaluation/`, document measured results, and tag MVP release.

---

## 4. Technical Risks & Mitigations

| Risk | Likelihood | Impact | Mitigation |
| :--- | :--- | :--- | :--- |
| **`gemini-3.8-live` returns `1008` in `asia-south1` or due to missing allowlist** | Medium–High | Critical | Test `asia-south1` and `global` on Day 1 morning; apply for Model Garden allowlist/enablement immediately if needed; parameterize `VERTEX_LIVE_LOCATION` so backend switches cleanly without code changes. |
| **Expo PCM audio playback stutter or speaker-to-mic echo** | High | Critical | Spike on Day 1 on physical Android hardware; enable OS `VOICE_COMMUNICATION` / hardware AEC; use ring-buffer queue for 24 kHz playback; fallback to custom Kotlin `ExpoModule` if JS-bridge library lags. |
| **Vertex AI Gemini Live Tamil dialect drift (reverting to textbook Tamil or English)** | Medium | High | Explicit system prompt reinforcement per Google's non-English Live API guidance + dialect-specific few-shot style examples + `output_audio_transcription` verification in `evaluation/`. |
| **False memory hallucinations** | Medium | High | Strict `source_quote` verbatim check + `extraction_confidence >= 0.70` gate + mandatory `pending_approval` review before memory enters prompt context. |
| **WebSocket drop during long conversations (>10 min Vertex / >60 min Cloud Run)** | High | Medium | Backend enables `SessionResumptionConfig` + `ContextWindowCompressionConfig`, catches `go_away`, and reconnects transparently; mobile runs exponential-backoff reconnect using persistent `session_id`. |

---

## 5. Testing & Evaluation Methodology

All test suites live in `backend/tests/`, `mobile/__tests__/`, and `evaluation/`:

### 5.1 Automated Software Tests (CI-Ready)
1. **Backend Unit & Integration Tests (`pytest`):**
   - Firebase token verification & ownership enforcement (`401`/`403` tests).
   - **Privacy Firewall Test:** Prove a connected family member receives `403` or zero visibility into `users/{other_uid}/conversations` and private `memories`.
   - **Family Consent Lifecycle Test:** Invite -> Accept -> Send Voice Note -> Revoke -> Verify subsequent upload/playback fails with `403 CONNECTION_REVOKED`.
   - **Memory Grounding Validator:** Reject extracted candidate lacking `source_quote` or below `0.70` confidence; verify `DELETE /memories/{id}` removes document and vector from retrieval.
   - **WebSocket Relay Tests:** Mock Vertex Live session to test `auth` handshake timeout (`4401`), `interrupted` frame forwarding, `live_session_resumption_update` persistence, and `go_away` resumption.
2. **Mobile Component & State Tests (`jest` / React Native Testing Library):**
   - Accessibility checks (minimum touch target sizes, font scaling, live caption rendering, clear mic-active indicator).
   - Playback queue flush on `assistant.interrupted` event.

### 5.2 AI & Regional Tamil Evaluation (`evaluation/`)
1. **3-Dialect Conversational Benchmark (Coimbatore, Tirunelveli, Chennai):**
   - 30+ scripted audio/text prompts (10 per dialect, mixing pure spoken Tamil and Tanglish).
   - Graded by native Tamil speakers on a 1–5 rubric across:
     - *Naturalness (Spoken vs Literary Tamil)*
     - *Dialect & Cultural Recognition*
     - *Tanglish Code-Switching Fluidity*
     - *Warmth & Non-Clinical Boundary Adherence*
2. **Memory Extraction & Retrieval Benchmark:**
   - Curated 10-session synthetic transcript dataset with known ground-truth facts + distractors/hypotheticals (e.g., *"நான் ஒருவேளை ஊட்டி போலாம்னு நினைக்கிறேன்"* must not be saved as *"Lives in Ooty"*).
   - Metrics: Candidate Precision, Grounding Accuracy (`source_quote` validity), False-Memory Rate (target: **0% ungrounded assertions**), and Top-5 Vector Retrieval Recall in Tamil/Tanglish.
3. **End-to-End Voice Latency & Barge-In Benchmark:**
   - Measure Time-to-First-Audio-Byte (TTFAB) from end-of-speech over mobile/Wi-Fi to Cloud Run `asia-south1` (comparing `asia-south1` vs `global` Vertex Live endpoint if applicable).

---

## 6. Recommended Immediate Next Step

**Execute Day 1 Technical Spikes before scaffolding full app features:**
1. Run a minimal Vertex AI Live API Python verification script against **`gemini-3.8-live`** in **`asia-south1`** (and **`global`** fallback if `1008` occurs) to empirically verify project access, SDK configuration (`vertexai=True` vs `enterprise=True`), Tamil audio response quality, `SessionResumptionConfig`, `ContextWindowCompressionConfig`, and `gemini-embedding-001` (`768` dim) behavior.
2. Build a minimal Expo Development Client on a physical Android device to validate `16 kHz` PCM mic capture (with hardware AEC) + `24 kHz` PCM playback before building UI screens on top.
