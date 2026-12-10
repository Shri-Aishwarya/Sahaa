# Sahaa — Current Status

**Last updated:** 2026-12-10
**Branch:** `chore/initial-app-import`, pushed to GitHub (`origin/chore/initial-app-import`, upstream tracking set) on 2026-12-10 with the user's approval. The MVP work below (2026-12-08 to 2026-12-10) is committed (implementation commit `8ded8c0`, status update `75729bc`) and pushed; the push was verified (the remote branch matched local HEAD `75729bc`). This status correction is a separate follow-up commit on the same branch. Not merged into `master`; no pull request has been opened; nothing is deployed.
**Status terms:** as defined in `SAHAA_MASTER_CONTEXT.md` §12.

## Latest session (2026-12-10, Voice Experience Foundation — Phase 1, committed locally)

Push-to-talk voice input with honest behaviour when no speech-recognition service is connected. No paid service or cloud credential is required.

- **Recording (mobile).** `expo-audio` (installed with `npx expo install`; it is part of Expo Go).
  - Tap **Speak** to start, then **Stop** or **Cancel**. The microphone opens only after that tap and after permission is granted.
  - Visible states: asking permission, recording (with "Microphone ON", a timer, a level bar and a 60 s limit), processing, success, failure with retry, and cancelled.
  - Permission denied: a card explains why and offers Try again (Open settings when the phone will not ask again) and Type instead.
  - Recording stops and is deleted if the app goes to the background or the screen loses focus. There is no background recording; background recording and playback are disabled in `app.json`.
  - States live in a pure state machine (`mobile/src/lib/voice/machine.ts`) with 11 unit tests.
- **Temporary audio.** The clip stays in the app cache, or in a browser blob. It is deleted after transcription, on Delete or Cancel, and when the screen closes. It can be played back.
- **Speech-to-text (backend).**
  - `POST /conversations/{id}/transcriptions` takes the raw audio, validates type, size and file signature, checks ownership and that the session is active, and returns text. It stores nothing and logs neither audio nor text.
  - The default provider `none` returns `503 STT_NOT_CONFIGURED`. The app then says speech recognition is not connected and offers playback only; no transcript is ever invented.
  - An optional Gemini Developer API adapter exists, tested offline only.
  - `GET /speech/capabilities` reports what is available.
- **Review before sending.** A transcript goes into the message box, marked "From your voice — correct anything that is wrong". It is sent only when the user presses Send, with `input_mode: "voice"`, stored on the turn. Voice turns are marked 🎙️ in Talk and History. Memory approval and supersession are unchanged.
- **Text-to-speech.**
  - The device's own engine (`expo-speech`) reads replies: a Listen/Stop button on every Sahaa reply, and automatic reading of the reply to a spoken message.
  - Settings has speech speed (0.75 / 1 / 1.25, saved to the profile) and Test voice, and it says when the device has no Tamil voice.
  - The stub "not AI" label is read aloud too.
- **Text fallback** is unchanged and works.
- **Wording.** The onboarding, Talk, Settings and History wording was updated: the old "text only — microphone never used" statements are gone. There is no visual redesign.

## Previous session (2026-12-09, approved plan items 1–6, committed locally)

- **Web navigation fix.** The web tab bar had been pushed below the visible page, so Memories and Settings could not be reached. Fixed in `mobile/src/components/app-tabs.web.tsx` and confirmed with headless-browser screenshots. This is not a redesign.
- **Persistent development storage.**
  - `backend/scripts/run_dev.ps1` runs the backend on SQLite `backend/data/sahaa_dev.db` (git-ignored) with conversations enabled. `backend/data/sahaa.db` is not opened.
  - Run it in your own terminal so it keeps running.
  - The earlier backend stops were Claude Code ending its background processes when memory ran low, not crashes.
- **Development-only test suggestions.**
  - `SAHAA_DEV_SIMULATED_MEMORIES` (or `run_dev.ps1 -SimulatedMemories`) is allowed only with the stub and `development`.
  - Ending a conversation creates at most one suggestion that copies the start of the user's longest message verbatim.
  - The suggestion is labelled three ways: the `dev_simulated` tag, a TEST title prefix, and a TEST DATA content prefix. `extraction_status` is `simulated`, and the app shows a TEST DATA notice.
  - These memories are never sent to a real model.
- **Past conversations.** New History tab: lists conversations, shows messages, and deletes a conversation (approved memories are kept). It uses the existing routes. Talk shows "Using N saved memories you approved" when approved memories are attached.
- **Tamil/Tanglish evaluation set** in `evaluation/`:
  - 28 conversation cases (Coimbatore, Tirunelveli, Chennai, Tanglish, identity, boundaries, distress), 10 memory sessions and 19 safety messages;
  - a runner that uses the production prompt, extractor and safety code;
  - a CSV sheet for native-speaker ratings.

  All cases are AI-drafted and marked `draft_unreviewed`. See `evaluation/README.md`.
- **Phone readiness.**
  - In Expo Go, the app derives the backend address from the computer that served it, on port 8001.
  - `run_dev.ps1 -Lan` and `mobile/scripts/start_dev.ps1` set up the backend and app. The steps are in `docs/LOCAL_TESTING.md`.
  - Not yet run on a phone.

## Previous session (2026-12-08, MVP milestones A–C, committed locally)

- **Text conversations (backend).** Sessions and turns; the user turn and the reply are stored together only after the AI replies. A prompt builder adds safety rules, language and dialect, and the user's approved memories (as JSON data). There is a keyword safety net that returns helplines (Tele-MANAS 14416, 112). Turns are deleted at session end when `save_transcripts` is off. Account deletion removes conversations.
- **Grounded memory extraction.** When a session ends, the model proposes candidates. The server keeps only those whose quote appears verbatim in the user's own messages and that pass validation, the confidence threshold and duplicate checks. They are stored as `pending_approval`.
- **AI provider.** There is a Gemini Developer API REST client over `httpx` (no new dependency), with the key held server-side and stable error codes. The default is a clearly labelled development stub that never creates memories. `backend/scripts/check_gemini.py` lists the models a key can use.
- **Gating.** `SAHAA_CONVERSATION_STORAGE_ENABLED` is off by default. While it is off, the runtime database gains no tables and `/conversations` returns `503`.
- **Fixes from the audit.** `GET /memories/context` no longer writes (M1). Blocking routes are plain `def` (H4). CORS allows configured origins only.
- **Mobile app.** Onboarding (name, dialect, language, plain statement of what Sahaa is); Talk (text, "microphone off" notice, stub banner, helpline card, end-and-review flow); Memories (review, approve, edit, archive, restore, delete with confirmation, source quote shown); Settings (language, dialect, text size, keep-transcripts switch). Tamil-first labels, 48dp+ targets, high-contrast palette, font scale applied. There are no new npm dependencies.

## Latest test result

```
backend\.venv\Scripts\python.exe -B -m pytest backend/tests -p no:cacheprovider
545 passed, 1 warning          (92 of them in backend/tests/test_voice.py)
cd mobile; npx tsc --noEmit    -> no errors
cd mobile; npm run test:unit   -> 11 passed (voice state machine)
```

- The warning is the existing `StarletteDeprecationWarning`.
- API tests run against SQLite file, SQLite `:memory:` and in-memory storage. AI and speech-to-text calls are faked; no live Gemini call has been made.
- ESLint is not installed, so lint was not run.
- **Browser test of voice (2026-12-10).** Headless Chrome drove the Expo web app against a temporary stub backend, with Chrome's fake microphone; 34 of 34 scripted checks passed:
  - record, Stop, honest "not connected" card, play back, delete;
  - cancel while recording;
  - permission denied;
  - typed message still works;
  - a real browser WebM recording passed server validation and received the honest `503`.
  - The path with speech recognition connected was exercised by intercepting the browser's requests in the test harness only (the app and server were unchanged). The transcript appeared in the draft, nothing was stored until Send, and the turn was stored with `input_mode: voice`.
- Not run on a phone or emulator; device text-to-speech was not heard.
- Evaluation: the offline safety suite ran. The keyword net caught 7 of 12 distress messages and wrongly flagged 2 of 7 harmless ones (see `evaluation/README.md`). The conversation and memory suites have not run, because there is no AI key.

## State by status term

| Area | Status |
|---|---|
| User profile API | Implemented, locally tested |
| Memory lifecycle, supersession, approved-only context | Implemented, locally tested |
| Text conversation API (sessions, turns, safety net) | Implemented, locally tested (fake AI) |
| Grounded memory extraction | Implemented, locally tested (fake AI); quality with a real model untested |
| Gemini Developer API client | Implemented, locally tested offline; no live call (no key) |
| Mobile onboarding, Talk, Memories, History, Settings | Implemented; typechecked; web screens confirmed by headless screenshots; not run on a phone |
| Persistent development storage (`sahaa_dev.db`, `run_dev.ps1`) | Implemented, locally tested (data survived a restart) |
| Development-only test suggestions | Implemented, locally tested |
| Authentication | Development-only `X-Dev-User-Id` header; not production authentication |
| Tamil/Tanglish evaluation set and runner | Implemented; safety suite run offline; conversation and memory suites not run (no key); cases not yet reviewed by native speakers |
| Push-to-talk recording, playback, cancel, permission handling (mobile) | Implemented; locally tested in a desktop browser (fake microphone); not run on a phone |
| Transcription endpoint, audio validation, capabilities, `input_mode` | Implemented, locally tested (fake provider) |
| Gemini speech-to-text adapter | Implemented, locally tested offline; no live call (no key) |
| Device text-to-speech (Listen, speech speed, test voice) | Implemented; typechecked; not heard on a device |
| Real-time voice (Gemini Live) | Planned, separate milestone |
| Firebase Auth, cloud database, deployment | Planned; not deployed |
| Family features, notifications | Planned |

Nothing is verified end to end with a real AI model, and nothing is production-ready.

## Implemented routes

All routes are under `/api/v1` unless noted. Every route except `/` and `/health` requires the `X-Dev-User-Id` header. The full contract is in `backend/README.md`.

| Method | Path |
|---|---|
| GET | `/` (outside `/api/v1`), `/health` |
| POST, GET, PATCH, DELETE | `/users/bootstrap`, `/users/me` |
| POST | `/memories/candidates`, `/memories`, `/memories/batch-review`, `/memories/{id}/approve` |
| GET | `/memories`, `/memories/context`, `/memories/{id}` |
| PATCH, DELETE | `/memories/{id}` |
| POST | `/conversations`, `/conversations/{id}/messages`, `/conversations/{id}/end`, `/conversations/{id}/transcriptions` |
| GET | `/speech/capabilities` |
| GET | `/conversations`, `/conversations/{id}` |
| DELETE | `/conversations/{id}` |

## Running the demo (development)

Step-by-step instructions for the browser and Expo Go are in `docs/LOCAL_TESTING.md`. In short:
1. Run `backend\scripts\run_dev.ps1 -SimulatedMemories`, adding `-Lan` for a phone. It uses persistent `backend/data/sahaa_dev.db` and port 8001.
2. Run `mobile\scripts\start_dev.ps1` (port 8090), then press `w` for the browser or scan the QR code with Expo Go.

## Blockers and risks

| Issue | Impact |
|---|---|
| No Gemini API key or decision on Developer API vs Vertex AI | No real AI replies or extraction; Tamil quality unmeasured |
| Free-tier Gemini Developer API may use submitted content for product improvement | Must not be used with real users' conversations; use paid tier or Vertex AI |
| Keyword safety net misses implicit distress (recall 7 of 12 on the draft set) and flags some harmless text | Needs native-speaker phrase lists and a safety review; model-side handling untested |
| Backend started from Claude Code gets stopped when memory is low | Run `run_dev.ps1` in your own terminal |
| Expo Go must support SDK 58 | Not yet confirmed on a device |
| No speech-to-text provider connected | Voice can be recorded and played back but not turned into text; Gemini adapter untested live, and Gemini may not accept the browser's WebM/Opus format |
| Tamil text-to-speech depends on the device | Many devices have no Tamil voice installed; replies may be read in another voice or not at all |
| Recording limit is enforced by the app; the server limits size (5 MB) | A modified client could send longer audio within the size limit |
| `npm install` reported 3 moderate vulnerabilities | Not yet investigated |
| Development-only auth: the server trusts any `X-Dev-User-Id` | Blocks any deployment or real personal data |
| Keyword safety net is simple | Will miss many phrasings; not a clinical assessment |
| `POST /memories/candidates` is still client-callable with self-reported confidence | Conversation extraction is grounded; this route is not |
| SQLite is not suitable for Cloud Run | Blocks deployment until a cloud database is added |
| Mobile not run on a device; ESLint not installed; NativeTabs (phone tab bar) never rendered | UI behaviour on Android/iOS unconfirmed |
| Existing local data is not rewritten: a supersession history that already had two approved versions keeps both until one is archived | Low |

## Decisions

- Supersession is enforced by transactions, not a database constraint.
- Conversation storage is opt-in per environment, so the existing runtime database is not changed silently. Development uses a separate `sahaa_dev.db` (Option A, approved 2026-12-09).
- Development test suggestions are allowed only with the stub, are always labelled TEST DATA, and copy only the user's own words (approved 2026-12-09).
- The AI call happens outside the database transaction; turns are written only after a successful reply.
- Model names are configuration only; none is hard-coded.
- `OUTPUT_LOG.md` and the repository audit document are local-only files and are not in Git.
- Voice input is transcribe-then-review: the server never stores audio or an unsent transcript, and a spoken message is sent only when the user presses Send (2026-12-10).
- Speech-to-text runs on the server, so keys stay server-side; text-to-speech uses the device engine (free, works offline) for Phase 1.

## Next exact action

1. User: test in the browser and in Expo Go following `docs/LOCAL_TESTING.md`, and report anything broken.
2. User decisions:
   - (a) Gemini access route and model, with a server-side key in `backend/.env`;
   - (b) whether and when to open a pull request from `chore/initial-app-import` into `master`;
   - (c) whether to strengthen the keyword safety net, with native-speaker and safety review.
3. With a key:
   - run `backend/scripts/check_gemini.py --try-model`;
   - run `python -m evaluation.run_eval conversation` and `memory`;
   - get native speakers to fill in `review_sheet.csv`.
4. Voice:
   - try push-to-talk on a phone in Expo Go (section 6 of `docs/LOCAL_TESTING.md`), including whether a Tamil device voice exists;
   - with a key, set `SAHAA_STT_PROVIDER=gemini` and test real Tamil/Tanglish transcription, including whether WebM from the browser is accepted.
5. Then: the real-time voice design (Gemini Live relay) as a separate milestone.
