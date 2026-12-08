# SAHAA --- MASTER PROJECT CONTEXT

**Project name:** Sahaa (சகா)\
**Meaning:** Friend / companion\
**Document purpose:** Permanent reference for product vision,
principles, architecture, technical decisions, and development
direction.\
**Last consolidated:** 4 December 2026

------------------------------------------------------------------------

## 1. Product vision

Sahaa is a Tamil-first, voice-based AI companion designed for anyone
experiencing loneliness, social isolation, or a lack of meaningful
everyday interaction, regardless of age, gender, family structure, or
background.

The idea was inspired by an observation about a mother whose children
had moved away. Everyday moments, thoughts, interests, stories, and
experiences can go unshared when nobody is immediately available to talk
to. That experience inspired Sahaa, but it does **not** limit the
intended audience to mothers, women, or older adults.

Sahaa should provide warm, natural, culturally aware conversations;
remember meaningful details with the user's permission; and help people
maintain meaningful connections with people and activities they care
about.

**Core philosophy: Sahaa should remember a person's life, not merely
their data.**

### Product positioning

-   Tamil-first, voice-based AI companionship.
-   Initial language experience: Tamil (`ta-IN`) and Tanglish
    (Tamil-English code-switching).
-   Initial dialect evaluation: Coimbatore, Tirunelveli, and Chennai
    Tamil.
-   Long-term direction: support for additional Indian languages.
-   Mobile-first application.
-   Designed for inclusive everyday companionship, not for one age group
    or family role.

Sahaa is not a clinical or mental-health treatment product. It must not
claim to diagnose or treat conditions, pretend to be human, or replace
family, friends, or professional support.

------------------------------------------------------------------------

## 2. Four non-negotiable product pillars

All four pillars must remain part of the product vision. They may be
implemented in stages, but must not be removed simply to meet a short
deadline.

### Pillar 1 --- Regional language and cultural intelligence

Sahaa should: - Hold natural conversations in Tamil. - Understand and
respond to Tamil-English code-switching. - Handle colloquial expressions
and regional variations. - Respect cultural context without
stereotyping. - Be evaluated initially across Coimbatore, Tirunelveli,
and Chennai Tamil.

### Pillar 2 --- Personal memory and conversational continuity

Sahaa should: - Remember user-approved interests, preferences, stories,
experiences, and ongoing activities. - Identify possible memories from
conversations. - Present candidate memories to the user for approval
before saving. - Support inspection, editing, correction, and
deletion. - Retrieve relevant approved memories in later
conversations. - Avoid duplicates, unsupported claims, and false
memories.

### Pillar 3 --- Intergenerational and meaningful human connection

Sahaa should support: - Consent-based family or trusted-person
connections. - Voice messages between connected users. - Shared stories
and activities. - Optional reminders to connect. - Clear permissions and
revocation.

Private conversations and memories must never be shared automatically.
Every connection and sharing action requires explicit consent.

### Pillar 4 --- Accessibility-first voice companionship

Sahaa should provide: - Voice-first interaction. - Large, clear controls
and readable typography. - Simple navigation. - Adjustable speech speed
where supported. - Clear microphone and privacy controls. - Visible
recording state. - Explicit user-initiated recording; no continuous
background listening.

------------------------------------------------------------------------

## 3. Conversational principles and safety boundaries

Sahaa's conversational style should be warm, friendly, patient,
respectful, culturally aware, conversational, and non-judgmental. It
should listen rather than turn every interaction into advice. It should
ask gentle follow-up questions, respect boundaries, and avoid being
intrusive.

Sahaa must not: - Pretend to be human or claim to have human emotions or
experiences. - Replace family, friends, or professional support. -
Discourage human relationships. - Encourage emotional dependency. -
Claim to diagnose or treat mental-health conditions. - Share private
conversations or memories automatically. - Save personal memories
without appropriate user consent. - Invent facts about the user.

If a user expresses serious distress or immediate danger, Sahaa should
respond supportively and encourage appropriate human assistance.

Privacy and user agency are foundational product requirements, not
optional later enhancements.

------------------------------------------------------------------------

## 4. Intended technology stack

The following is the intended architecture. Not every component has been
integrated or verified.

  -----------------------------------------------------------------------
  Layer                   Intended technology     Purpose
  ----------------------- ----------------------- -----------------------
  Mobile application      React Native            Build the Android/iOS
                                                  app

  Mobile framework        Expo                    Simplify React Native
                                                  development, builds,
                                                  and device testing

  Language                TypeScript              Add type checking to
                                                  mobile code

  UI styling              NativeWind and/or React Build a consistent
                          Native components       interface

  Backend                 Python 3.12 + FastAPI   Provide APIs and
                                                  coordinate AI/cloud
                                                  services

  Conversational AI       Gemini Live API         Real-time voice
                                                  conversation

  Cloud AI platform       Google Vertex AI        Managed access to
                                                  supported Gemini models

  Database                Firebase Firestore      Cloud persistence

  Authentication          Firebase Authentication User identity and
                                                  sign-in

  Embeddings              Gemini embedding model  Represent memories for
                          (candidate)             semantic retrieval

  Vector retrieval        Firestore vector search Find relevant approved
                          (candidate)             memories

  File storage            Cloud Storage for       Store voice messages
                          Firebase                and other media

  Notifications           Expo Notifications      Deliver user-approved
                                                  reminders and
                                                  notifications

  Deployment              Google Cloud Run        Host the backend

  Version control         Git + GitHub            Track source code and
                                                  collaboration

  AI engineering agent    Claude Code             Primary engineering
                                                  agent: implementation,
                                                  testing and repository
                                                  work

  AI technical reviewer   ChatGPT                 Technical review of
                                                  plans, designs and
                                                  results

  Previous coding tool    Google Antigravity      Previously used;
                                                  secondary, not the
                                                  primary workflow
  -----------------------------------------------------------------------

### Important technology caveats

-   This stack is a plan, not proof of integration.
-   Keep permanent cloud/API credentials out of the mobile app and
    GitHub.
-   The backend should mediate access to Gemini Live and other
    privileged cloud services.
-   Verify current Google documentation, model availability, SDK
    interfaces, regions, quotas, permissions, and billing before
    implementing Vertex AI integrations.
-   Previous model/region assumptions such as `gemini-3.8-live`,
    `asia-south1`, `global`, or specific allowlist behavior are
    unverified and must not be treated as facts.
-   Real-time raw PCM audio may require an Expo Development Build or
    native audio support; do not assume Expo Go is sufficient.
-   Proposed audio formats such as 16 kHz mono PCM input and 24 kHz mono
    PCM output must be confirmed against the selected API and tested on
    a physical device.
-   Firestore vector dimensions and embedding model configuration must
    be verified before creating production indexes.

------------------------------------------------------------------------

## 5. Intended system architecture

Sahaa is planned as a three-tier system.

### Tier 1 --- Mobile application

Responsibilities: - Onboarding and authentication. - Language and
dialect preferences. - Home and voice conversation interface. -
Microphone capture and audio playback. - Live captions and conversation
history. - Memory review, approval, editing, and deletion. - Family
connections and voice messages. - Notification preferences. -
Accessibility and privacy settings.

### Tier 2 --- FastAPI backend

Responsibilities: - REST APIs and WebSocket voice sessions. -
Authentication token validation. - Gemini Live orchestration and audio
relay. - Memory candidate extraction and approval enforcement. - Memory
storage and retrieval. - Family invitations, consent, and message
authorization. - Notification registration and scheduling. - Security,
validation, error handling, and observability.

### Tier 3 --- Cloud services

Intended services: - Vertex AI / Gemini Live. - Firestore. - Firebase
Authentication. - Cloud Storage. - Cloud Run. - Vector retrieval.

### Intended voice flow

1.  User opens the app and authenticates.
2.  User explicitly starts a voice conversation.
3.  App requests a session from the backend.
4.  Backend verifies identity and retrieves relevant approved memories.
5.  Backend establishes the supported Gemini Live connection.
6.  Audio is relayed between mobile and the model through the backend or
    a verified secure session design.
7.  Model response audio and text are relayed to the app.
8.  Candidate memories may be extracted from the conversation.
9.  User reviews and approves candidate memories before persistent
    storage.

### Intended memory flow

Conversation → memory extraction → candidate memory → user approval →
persistent storage → embedding/indexing → relevant retrieval in a future
conversation.

Only approved memories may be used as persistent personal context.

### Intended family connection flow

1.  User A sends an invitation.
2.  User B accepts or declines.
3.  A connection is created only after explicit consent.
4.  Voice messages are shared only with the intended recipient.
5.  Either user can revoke the connection.
6.  Revocation removes the other party's access according to the defined
    retention and deletion policy.

------------------------------------------------------------------------

## 6. Data model and API direction

### Proposed Firestore collections

-   `users`
-   `memories`
-   `conversations`
-   `turns`
-   `family_invites`
-   `family_connections`
-   `family_voice_messages`
-   `family_reminders`
-   `push_tokens`

Large audio files should be stored in Cloud Storage rather than
Firestore documents.

All data access must be scoped to the authenticated user. Security rules
and backend authorization must prevent cross-user access.

### Proposed API groups

Base path: `/api/v1`

-   Users: bootstrap, get/update current profile, delete profile.
-   Voice: create session, WebSocket audio stream, end session.
-   Conversations: list, retrieve, delete.
-   Memories: list, create candidate, approve, edit, retrieve context,
    delete.
-   Family: invitations, acceptance, connection revocation, voice
    messages.
-   Notifications: register device token and update preferences.

The current implemented routes are listed in `CURRENT_STATUS.md`. The
API design document is a specification; do not assume every proposed
route exists.

------------------------------------------------------------------------

## 7. Security, privacy, and consent requirements

-   Firebase Authentication is the intended production identity
    provider.
-   Backend must validate Firebase ID tokens.
-   Every user resource must be scoped to the authenticated identity.
-   Family features require explicit consent and authorization.
-   No permanent secrets in the mobile app or source repository.
-   Use environment variables locally and an appropriate secrets manager
    in deployment.
-   Microphone access must be permission-based and visibly indicated.
-   No continuous background listening.
-   Define audio retention and deletion policies.
-   Users must be able to inspect, edit, and delete their memories.
-   Collect only data necessary for the product.
-   Revoking a family connection must remove access.
-   Test cross-user isolation, consent enforcement, revocation, and
    deletion.
-   Do not share private conversations or memory content with family
    members by default.

------------------------------------------------------------------------

## 8. Evaluation strategy

### Tamil and conversational quality

Build a test set covering: - Tamil. - Tanglish. - Colloquial
expressions. - Coimbatore, Tirunelveli, and Chennai variations. -
Ambiguous phrases. - Everyday situations and follow-up conversations.

Evaluate: - Speech recognition accuracy. - Intent understanding. -
Response relevance and naturalness. - Code-switching. - Prosody and
voice quality. - Latency. - Interruption handling. - Error recovery.

### Memory quality

Evaluate: - Extraction correctness. - Source grounding. - Approval
enforcement. - Retrieval relevance. - Recall accuracy. - Duplicate
handling. - User correction and deletion. - False-memory rate.

### Accessibility and privacy

Evaluate: - Whether a new user can start and stop a conversation. -
Readability and control clarity. - Audio intelligibility and
speech-speed controls. - Visible microphone state. - No cross-user
access. - No unauthorized family access. - Consent enforcement and
revocation. - Data deletion and secret handling.

### Performance and reliability

Evaluate: - Session establishment time. - End-to-end voice latency. -
Interruption handling. - Reconnection. - Memory retrieval latency. -
Backend error recovery. - Availability.

Never invent evaluation results. Record evidence from actual tests and
user trials.

------------------------------------------------------------------------

## 9. Development roadmap

The original plan was an intensive short sprint, but quality and
verified functionality take priority over an arbitrary deadline.

Suggested implementation phases:

1.  Environment and external integration verification.
2.  Expo mobile shell and FastAPI backend.
3.  Authentication and user profile.
4.  Voice integration and Tamil/Tanglish experience.
5.  Personal memory extraction, approval, storage, and retrieval.
6.  Family invitations, consent, voice messages, and reminders.
7.  Accessibility, history, settings, and privacy controls.
8.  Integration testing, evaluation, deployment, and Android demo.

Features may be staged, but all four pillars remain in scope.

Potential later extensions: - More Indian languages. - Phone-call
companion. - Physical speaker. - Improved dialect adaptation. - Richer
shared activities.

Deferring these extensions does not mean removing them from the
long-term vision.

------------------------------------------------------------------------

## 10. Repository and development environment

The local clone location is machine-specific and is not recorded here.

GitHub repository:

`https://github.com/Shri-Aishwarya/Sahaa.git`

Known top-level structure:

``` text
Sahaa/
├── assets/
├── backend/
├── docs/
├── evaluation/
├── mobile/
└── .git/
```

The backend has been refactored into a modular FastAPI structure, with
local SQLite persistence and automated tests. The Expo app began from a
TypeScript scaffold and has had an initial Sahaa home screen
implemented. Inspect the current repository before assuming exact file
contents or state.

### Development environment facts previously reported

-   Windows 11.
-   Python 3.12 is the intended backend interpreter.
-   Node.js and npm are installed.
-   Claude Code is the primary engineering agent; ChatGPT acts as
    technical reviewer. Google Antigravity was used previously and is
    now a secondary tool, not the primary workflow.
-   Git repository branch was `master` at the time of initial setup.
-   Initial documentation commit was `7839c9c`.
-   Verify current Git status and latest commit before making changes.

### Working style

The user prefers: - Practical, step-by-step explanations. - Brief,
simple explanations of unfamiliar tools and why each is being used. -
Exact Windows PowerShell commands. - Clear instructions about which
terminal to use. - One action at a time when troubleshooting. - Honest
reporting of implementation and test status.

Do not repeat steps the user has already completed. Inspect the
repository and current status first.

------------------------------------------------------------------------

## 11. Project documentation

The repository originally included:

-   `docs/PRODUCT_VISION.md`
-   `docs/SYSTEM_ARCHITECTURE.md`
-   `docs/DATABASE_SCHEMA.md`
-   `docs/API_DESIGN.md`
-   `docs/DEVELOPMENT_ROADMAP.md`

Two operational documents should be maintained:

### `SAHAA_MASTER_CONTEXT.md`

This document is the durable product and architecture reference. Update
it when foundational product or technical decisions change.

### `CURRENT_STATUS.md`

This is the short, frequently updated operational document. It should
record: - Last updated date. - What was implemented in the latest
session. - Files created or modified. - Commands executed. - Tests and
exact results. - Current errors and blockers. - Decisions made. - Next
exact action.

At the end of substantial development sessions, update
`CURRENT_STATUS.md`. Do not claim to have edited the user's local
repository unless the file was actually changed there.

------------------------------------------------------------------------

## 12. Status terminology --- use consistently

-   **Planned:** Described as a future task or requirement.
-   **Documented:** Written in project documentation.
-   **Implemented:** Code exists.
-   **Locally tested:** Code was executed and tested locally.
-   **Verified:** Behavior was demonstrated with actual integration or
    test evidence.
-   **Deployed:** Running in the intended target environment.

Do not conflate these labels. A mock implementation is not a real
integration. A passing unit test does not prove a cloud service works.

------------------------------------------------------------------------

## 13. Current known project position (4 December 2026)

The backend foundation has progressed beyond the original
documentation-only stage.

Reported completed backend work: - Root `.gitignore` and backend
dependency manifest. - Modular FastAPI application and versioned
routing. - Centralized configuration and exception handling. -
Development-only user identity header. - User profile Pydantic models
and services. - Memory models, services, and CRUD endpoints. -
Repository interfaces and in-memory implementation. - SQLite repository
implementation and persistent local database. - Automated tests for
health, users, memories, persistence, ownership, and transaction
behavior.

Latest reported automated test result: **17 passed, 1 warning**.

A local user profile was manually created and successfully retrieved
after restarting the backend, demonstrating SQLite persistence for that
profile.

The memory lifecycle still needs manual HTTP verification: create a
candidate, confirm pending approval, approve it, retrieve it after a
restart, and confirm another development user cannot access it.

### Known unverified or unimplemented areas

-   Firebase Authentication.
-   Firestore cloud persistence and security rules.
-   Vertex AI access and Gemini Live integration.
-   Real-time mobile audio capture, streaming, and playback.
-   AI-driven memory extraction and semantic embeddings.
-   Family invitations, consent, and voice messages.
-   Push notifications.
-   Complete mobile-backend integration.
-   Production deployment and real-user evaluation.

Google Cloud access was previously blocked by account verification
issues involving a phone under repair. Do not assume project creation,
billing, API enablement, IAM configuration, or model access has been
completed.

Continue local development where useful while the cloud access issue is
resolved.

For the precise latest implementation state and immediate next action,
consult `CURRENT_STATUS.md` rather than treating this historical summary
as a live repository inspection.

------------------------------------------------------------------------

## 14. Rules for future development sessions

1.  Preserve the inclusive Sahaa product vision and all four pillars.
2.  Treat this document as the durable product and architecture
    reference.
3.  Read `CURRENT_STATUS.md` to determine the latest implementation
    state.
4.  Inspect actual files and schemas before editing or suggesting API
    request bodies.
5.  Explain unfamiliar technologies simply, including why they are being
    used.
6.  Use Claude Code as the primary engineering agent, with ChatGPT as
    technical reviewer. Antigravity is a secondary tool, not the
    primary workflow.
7.  Use Windows PowerShell commands and identify the correct terminal.
8.  Guide the user one step at a time when hands-on verification is
    required.
9.  Keep code modular, typed, testable, secure, and production-oriented.
10. Do not add packages without a clear need.
11. Do not introduce unverified cloud integrations or label mocks as
    real services.
12. Do not modify mobile files or documentation unnecessarily; explain
    and justify necessary changes.
13. Run the complete relevant test suite after implementation and report
    exact results.
14. Report every file created or modified.
15. Do not commit or push to GitHub without the user's explicit
    approval.
16. Do not compromise the product vision merely to meet a short
    schedule.
17. At the end of substantial sessions, update `CURRENT_STATUS.md` with
    evidence and the next exact action.

**The goal is not merely to build a chatbot. The goal is to build Sahaa:
a culturally aware, voice-first companion that remembers meaningful
parts of a person's life with consent and helps strengthen, rather than
replace, human connection.**
