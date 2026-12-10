# Testing Sahaa locally (development build)

This is a **text-only development build**. Replies are labelled placeholders until a Gemini key is configured, and sign-in is a development placeholder, so do not enter real personal information.

You need two terminals (PowerShell), both opened in the repository folder. Keep both open while testing.

## 1. Start the backend (terminal 1)

```powershell
powershell -ExecutionPolicy Bypass -File backend\scripts\run_dev.ps1 -SimulatedMemories
```

- Data is saved in `backend/data/sahaa_dev.db`, so profiles, conversations and memories survive restarts. `backend/data/sahaa.db` is not used.
- `-SimulatedMemories` makes the end of each conversation create one **TEST** suggestion that copies a sentence you typed. It is clearly labelled and is not AI. Leave the flag out to see the normal no-AI behaviour ("No new memories to review").
- For a phone, add `-Lan` (see section 3).
- Ready when it prints `Uvicorn running on http://...:8001`. Check: <http://127.0.0.1:8001/api/v1/health> shows `{"status":"ok", ...}`.

## 2. Start the app (terminal 2)

```powershell
powershell -ExecutionPolicy Bypass -File mobile\scripts\start_dev.ps1
```

- Port 8090 must be free: stop any earlier Expo server first with Ctrl+C in its terminal.
- When the QR code appears, press **w** to open the browser at <http://localhost:8090>, or scan the code with a phone (section 3). The first load takes a minute while the bundle builds.

## 3. On your phone with Expo Go

1. Install **Expo Go** from the Play Store or App Store. This project uses Expo SDK 58; if Expo Go says the project is incompatible, report it rather than changing versions.
2. Put the phone and the computer on the **same Wi-Fi**. Guest networks often block devices from reaching each other.
3. Start the backend with `-Lan`:
   ```powershell
   powershell -ExecutionPolicy Bypass -File backend\scripts\run_dev.ps1 -SimulatedMemories -Lan
   ```
   It prints the address the phone will use, for example `http://192.168.1.5:8001`.
4. If Windows Firewall asks, allow **Python** and **Node.js** on **private networks only**.
5. Start the app (section 2) and scan the QR code: with Expo Go on Android, or with the Camera app on iPhone.
6. The app finds the backend by itself, using the computer that served it on port 8001. **Settings → About this version** shows the server address it is using.
7. If the app says "Cannot reach the Sahaa server", open `http://<that address>/api/v1/health` in the phone's browser:
   - If that fails too, the firewall or Wi-Fi is blocking it.
   - If it works, check that the backend was started with `-Lan`.

`-Lan` makes the backend reachable from your network, and development sign-in trusts any user ID. Use it only on a trusted home network, and stop it (Ctrl+C) when you are done.

## 4. What to try

1. **Onboarding:** name, dialect, language. You will see the statements that Sahaa is an AI and that the microphone records only while you press Speak.
2. **Talk:**
   - Send a few messages; replies are labelled placeholders, not AI.
   - Try "எனக்கு வாழ பிடிக்கல" to see the helpline card.
   - Press **End**. With `-SimulatedMemories`, you will see a TEST suggestion notice.
3. **Memories → To review:**
   - The TEST card shows "You said: …".
   - Approve it, edit it, or discard it. Approved items move to **Saved**; **Stop using** moves them to **Archived**, where you can restore or delete them.
4. **Talk again:** a new conversation shows "Using N saved memories you approved", which proves approved memories are attached. The placeholder replies themselves do not use them; real AI is needed for that.
5. **History:** past conversations, with **Show messages** and **Delete** (approved memories are kept).
6. **Settings:**
   - Text size.
   - The keep-conversation-text switch: when it is off, a conversation's text is deleted when it ends, and History says so.
7. **Voice (push-to-talk):** see section 6.
8. **Persistence:** stop the backend (Ctrl+C), start it again, and refresh. Your profile, history and memories are still there.

## 5. Real AI (when a key is available)

1. Copy `backend/.env.example` to `backend/.env`.
2. Set `SAHAA_AI_PROVIDER=gemini`, `SAHAA_GEMINI_API_KEY` and `SAHAA_GEMINI_MODEL`.
3. Run `backend\.venv\Scripts\python.exe backend\scripts\check_gemini.py --try-model`.
4. Start the backend **without** `-SimulatedMemories`.
5. Test-suggestion memories are never sent to the model; delete them from **Memories** before a real demo.

## 6. Voice input (Phase 1)

Without a speech-recognition provider (the default), you can test everything
except turning speech into text:

1. On **Talk**, press **🎙️ Speak**. The first time, the browser or phone asks
   for microphone permission.
   - Deny it: a card explains why the microphone is needed, with **Try again**
     (or **Open settings** on a phone when it cannot ask again) and
     **Type instead**.
2. While recording you see **Microphone ON**, a timer (limit 60 s), a level bar,
   **Stop** and **Cancel**. Switching to another app or tab stops and deletes the
   recording.
3. Press **Stop**. Because speech recognition is not connected, the card says
   so and offers **Play back** (to check the microphone) and **Delete**. The
   recording has not been sent anywhere.
4. **Cancel** while recording: nothing is kept.
5. **Listen** on any Sahaa reply reads it with the device's voice. **Settings →
   Speech speed** changes the speed; **Test voice** plays a Tamil sample and the
   screen says whether the device has a Tamil voice. On Android, Tamil may need
   to be installed in the phone's text-to-speech settings.
6. Typing keeps working exactly as before.

With speech recognition connected (`SAHAA_STT_PROVIDER=gemini` and a key; not
yet tried live), Stop sends the recording for transcription and the text appears
in the message box, marked "From your voice — correct anything that is wrong".
Nothing is sent to Sahaa until you press **Send**; the message is then shown
with 🎙️ and stored as a voice turn. If Sahaa's reply arrives for a spoken
message, it is read aloud automatically; **Stop** ends it.

**Expo Go.** `expo-audio` and `expo-speech` are included in Expo Go, so no
development build should be needed. This has not yet been confirmed on a phone.
The microphone permission text in `app.json` only takes effect in a development
or store build; Expo Go shows its own wording.

