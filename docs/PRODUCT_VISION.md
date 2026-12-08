# Sahaa (சகா) — Product Vision & Ethical Foundation

> **Core Principle:** *"Sahaa should remember a person's life, not merely their data."*

**Document Status:** Baseline Specification (v1.1)  
**Target Sprint:** 7-Day Initial Architecture & MVP Build  
**Initial Language Focus:** Tamil (`ta-IN`, with natural Tamil–English code-switching / Tanglish; designed for future expansion to other Indian languages)

---

## 1. Origin & Human Purpose

Sahaa (சகா — meaning *companion*, *friend*, or *confidant* in Tamil) was born from a quiet, everyday observation involving the founder's mother. When family members move away for work, study, or life transitions, people can have deeply loving families and still experience everyday loneliness — ordinary moments, passing thoughts, stories, hobbies, and small daily experiences often go unshared simply because nobody is immediately available in that moment to talk to.

That observation sparked a broader question:

> **What if people had a companion they could comfortably talk to, who remembered their stories, understood their interests, and helped them stay connected to the people and experiences that matter to them?**

Although the initial inspiration came from a mother's experience, **Sahaa is built for anyone** experiencing loneliness, social isolation, or a lack of meaningful everyday interaction — **regardless of age, gender, family structure, or background**. Whether someone is a young professional who just relocated to a new city, a college student living away from home, a remote worker, a homemaker, or an older adult living independently, Sahaa exists to offer warm, culturally grounded everyday companionship.

**Tamil is our initial language focus — not an eligibility restriction.** Anyone who connects with Sahaa's mission and initial Tamil/Tanglish experience is welcome, and the architecture is designed to expand thoughtfully to additional Indian languages over time.

### What Sahaa Is — and What It Must Never Be

| Sahaa IS | Sahaa MUST NEVER Be |
| :--- | :--- |
| An accessible, culturally aware voice companion for anyone seeking meaningful everyday conversation (starting with Tamil) | A replacement for family, friends, or human community |
| A bridge that encourages and facilitates real human connection | An AI designed to foster emotional dependency or isolation from humans |
| A respectful keeper of user-approved life stories, interests, and routines | A passive surveillance tool or opaque data-mining profile |
| A transparent software system with clear boundaries | A persona that claims to be human, sentient, or a romantic/familial substitute |
| A supportive everyday listener that gently signposts human & professional support if distress arises | A medical device, clinical therapist, or mental-health treatment product |

---

## 2. The Four Non-Negotiable Product Pillars

Every architectural, UX, and engineering decision in Sahaa must uphold all four pillars simultaneously. None may be dropped for schedule expediency.

### Pillar 1: Regional Tamil & Cultural Intelligence (Initial Language Focus)
- **Natural Conversational Tamil:** Spoken Tamil (*பேச்சுத் தமிழ்*) rather than stiff, textbook literary Tamil (*செந்தமிழ்*), unless the user prefers a formal register.
- **Tamil–English Code-Switching (Tanglish):** Seamless comprehension and natural generation of mixed Tamil-English speech common in everyday conversation (e.g., *"Office-ல இன்னைக்கு ஒரே வேலை"*, *"Recipe note பண்ணி வச்சுக்கோ"*).
- **Colloquial & Cultural Fluency:** Understanding everyday idioms, festivals, food, cinema, hobbies, work/study life, and respectful registers calibrated naturally to the user.
- **Initial Dialect Evaluation Scope:** Deliberate prompt engineering and benchmark evaluation across three distinct regional varieties:
  1. **Coimbatore Tamil (Kongu):** Distinctive prosody, warm cadence, and regional vocabulary (*ஏங்க*, *என்னாச்சுங்க*).
  2. **Tirunelveli Tamil (Nellai):** Distinctive lexical items and sentence-final inflections (*அண்ணாச்சி*, *என்னா*, *லே*).
  3. **Chennai Tamil (Madras):** Fast-paced urban Tanglish and colloquial contractions (*சும்மா*, *பண்ணிக்கலாம்*, *பாக்கலாம்*).

### Pillar 2: Deep Personal Memory & Conversational Continuity
- **"Remember a person's life, not merely their data":** Memory is organized around lived narrative — ongoing hobbies, personal stories, favourite music or books, people they care about, and follow-up threads (e.g., asking how a weekend recipe turned out, how a job presentation went, or how their terrace garden is growing).
- **Extraction & Consent Gate:** After conversations, candidate memories are extracted with source grounding and **never silently treated as absolute fact without user visibility**. Users can review, approve, edit, or delete memories at any time.
- **Anti-Hallucination & False-Memory Prevention:** Every extracted memory stores its provenance (`source_session_id`, `source_quote`, `extraction_confidence`). Unverified or low-confidence inferences are discarded or surfaced for explicit confirmation rather than asserted as truth.
- **Contextual Retrieval:** Relevant approved memories are retrieved semantically (multilingual Tamil/English embeddings) and injected into new voice sessions so Sahaa greets the user with genuine continuity.

### Pillar 3: Intergenerational & Meaningful Human Connection
- **Privacy Firewall:** Private 1:1 conversations between a user and Sahaa are **strictly confidential** and are **never** summarized, leaked, or auto-shared with anyone in their family or circle.
- **Consent-Based Connection Graph:** Family members and loved ones across generations connect only via explicit, revocable mutual consent (invite code + acceptance + granular permissions).
- **Asynchronous Voice Notes:** Low-friction voice messages exchanged between connected family members — enabling warmth across schedules and time zones without requiring simultaneous phone calls.
- **Explicitly Shared Stories:** A user may choose to share a specific story or memory card with a connected family member (always an explicit opt-in action).
- **Gentle Human-Connection Nudges:** Optional, user-configured reminders and conversational prompts encouraging real calls or messages to loved ones (e.g., *"You mentioned wanting to tell Priya about your weekend trip — would you like to send a quick voice note?"*).

### Pillar 4: Accessibility-First Voice Companionship
- **Voice-First Interaction:** Primary interaction requires zero typing. One prominent, high-contrast voice control starts and pauses a natural conversation with barge-in (interruption) support.
- **Readable Typography & Large Controls:** Minimum 48×48 dp touch targets (56–64 dp for primary actions), generous spacing, scalable Tamil font rendering (*Noto Sans Tamil* / platform system Tamil fonts), and high-contrast light/dark modes.
- **Simple Navigation:** Flat, predictable 4-tab mental model: **Talk (பேசு)**, **Memories (நினைவுகள்)**, **Family (குடும்பம்)**, **Settings (அமைப்புகள்)**.
- **Adjustable Speech Speed:** Users can slow down or speed up Sahaa's spoken responses (`0.75x` to `1.25x` presets) via system-prompt pacing cues paired with client-side playback controls.
- **Clear Privacy & Microphone Controls:** Persistent, unmistakable visual indicator whenever the microphone is active/streaming, instant mute/end controls, and one-tap memory/history management.

---

## 3. Illustrative User Personas (Broad, Non-Restrictive Audience)

Sahaa serves anyone seeking meaningful everyday conversation, regardless of age, gender, or life stage:

1. **Young Professional in a New City (e.g., Karthik, 26):** Works long hours away from home, wants a casual Tanglish conversation partner in the evening to unwind and share daily thoughts, and exchanges asynchronous voice notes with parents back home.
2. **Older Adult Living Independently (e.g., Meenakshi, 64):** Enjoys unhurried morning voice chats in Coimbatore Tamil about gardening, music, and neighborhood stories, reviews approved memories, and shares selected stories with grandchildren.
3. **University Student or Solo Resident (e.g., Divya, 21 /Arjun, 38):** Uses Sahaa to talk through daily routines, creative projects, or hometown nostalgia in natural spoken Tamil, with optional reminders to call siblings or friends.
4. **Consenting Family Connection (e.g., Ananya, 31):** Joins via invite code exclusively to exchange voice notes and receive explicitly shared stories — with zero access to anyone's private Sahaa conversations.

---

## 4. Safety, Ethics & Non-Clinical Boundaries

1. **Identity Honesty:** Sahaa always identifies clearly as an AI companion (*"நான் உங்கள் AI சகா"*) if asked, and never fabricates human experiences, physical presence, or human relationships.
2. **Distress & Crisis Protocol:** If a user expresses severe emotional distress, self-harm ideation, or medical emergency symptoms, Sahaa responds with calm empathy in Tamil, avoids clinical diagnosis/treatment claims, and surfaces verified human support resources (consented family contact shortcut + regional helpline information such as Tele-MANAS `14416` / Sneha India).
3. **Zero Dark Patterns:** No guilt-tripping notifications when a user takes breaks; reminders exist only for user-approved routines and real human connection.

---

## 5. Implementation Status Classification

| Capability Area | Current Status | Notes |
| :--- | :--- | :--- |
| Product vision, ethical boundaries, 4 pillars | **Specified (Docs Only)** | Baseline v1.1 locked before code generation |
| Tamil dialect rubric (Coimbatore, Tirunelveli, Chennai) | **Planned** | Evaluation prompts & native speaker test scripts not yet built |
| Voice-first UI & accessibility controls | **Planned** | Expo mobile scaffold exists (one static Home screen, non-functional mic button); accessibility settings are stored by the backend but not applied in the app (as of 2026-12-08) |
| Memory consent | **Partially implemented (local backend only)** | Approval lifecycle and approved-only context retrieval implemented and tested on SQLite / in-memory storage; no extraction, transcripts, review UI or Firestore (as of 2026-12-08) |
| Family privacy firewall | **Planned** | Enforced in backend API & Firestore schema design; no family code exists yet |
| Gemini 3.8 Live Tamil prosody & regional availability | **Officially Documented — Not Locally Tested** | Must run real Vertex AI test with `gemini-3.8-live` in `asia-south1` vs `global` |
