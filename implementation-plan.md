# Meetify Implementation Plan

Meetify is a **cross-platform desktop agent** (Windows/macOS/Linux) built with Electron + Python that captures meetings (Zoom/Meet/Webex) and generates enterprise-grade notes. We will use ModelsLab for AI (LLM/chat, STT, etc.) and Resend for email. The plan below outlines **every step** from environment setup to final builds, including skill and tool integration.

## 1. Setup & Dependencies

- **Python Environment:** Create a Python 3.9+ virtual environment and install all libraries. Essential packages include:
  - `modelslab_py` (ModelsLab SDK),
  - `faster-whisper` and `pyannote.audio` (for STT and speaker diarization),
  - `weasyprint` (HTML to PDF),
  - `python-dotenv` (load .env),
  - `requests` (HTTP requests),
  - Additional libs: `sounddevice` or `pyaudio` for audio capture, `numpy`, etc.
- **Node/Electron Setup:** Install Node.js and initialize an Electron project:
  - `npm init` and install Electron (`npm install electron --save-dev`).
  - Add a frontend framework (e.g. ReactJS) and styling: we recommend **Tailwind CSS** for modern UI. Optionally include a UI component library (e.g. FlyonUI or DaisyUI) for buttons, modals, animations.
  - Install `electron-builder` (`npm install electron-builder --save-dev`) for packaging.
- **Modelslab and Other SDKs:**
  - Install ModelsLab Python SDK: `pip install modelslab_py`.
  - Set up any Modelslab CLI/Agent tools if needed (e.g. `agent-client`).
- **External Tools:**
  - **BlackHole (macOS):** Install the free [BlackHole virtual audio driver] on any Mac to capture system audio.
  - **Resend Email:** (for email notifications) – pip install `resend` (free tier available).
  - **Other:** FFmpeg for audio mixing (if needed), and any required system libs for WeasyPrint (Cairo, Pango, GDK-PixBuf).

## 2. Meeting Detection & Joining

- **Auto-Detection:** The app continuously monitors active applications and audio streams. When a Zoom/Meet/Webex window is active (detect via window title or process), Meetify will automatically start capture.
- **Manual Join Trigger:** Add a toggle or “Join Meeting” button in the UI: if clicked, prompt the user to paste a meeting URL (Google Meet/Zoom/Webex). Meetify opens a headless browser or uses the Web SDK to join that link as a silent participant (ensure the bot’s audio is muted).
- **Testing Note:** Provide a “Test Meeting” mode in UI so you can simulate a meeting without external invites.

## 3. Audio Capture & Processing

- **Audio Input:** Capture both microphone and system audio:
  - On **Windows/Linux**: use `sounddevice` or `PyAudio` to record speakers and mic.
  - On **macOS**: use BlackHole as default audio input device (set up a Multi-Output device so audio plays and is captured).
- **Noise Removal:** Apply a denoising filter (e.g. RNNoise) to reduce background noise.
- **Voice Activity Detection:** Split audio into speech segments (skip silence).
- **Speaker Diarization:** Use `pyannote.audio` to label segments by speaker. Store each segment with a speaker ID and a timestamp (offset in seconds).

## 4. Real-Time Clock Mapping

- **Meeting Start Time:** When capture begins, record the real-world start time (`datetime.now()`).
- **Timestamp Assignment:** For each transcript segment, compute its real timestamp = start_time + offset. This allows producing genuine “17:02 – 17:05” style blocks in the final notes. (E.g. if meeting started at 17:00:12 and segment is at +120s, tag it ~17:02:12.)

## 5. Transcription (STT)

- **Speech-to-Text (STT):** Send each audio chunk to ModelsLab’s Speech-to-Text API via `modelslab_py`. This returns text and speaker label (if multi-speaker ASR is supported) or just raw text (combine with diarization).
- **ModelsLab ASR:** Use Google’s Whisper-based STT model or Gemini’s Speech-to-Text if exposed. (Verify the best available STT on ModelsLab; e.g. a `whisper` or `speech-to-text` model from Modelslab’s list.) If the desired Gemini “2.5 Flash Native Audio” is not available on Modelslab (it is _not_ listed in our Modelslab model dump), fall back to local Whisper.

## 6. Transcript Storage

- Store raw transcript data in a database (SQLite for MVP, e.g. via `sqlite3`). Schema example: `meeting_id`, `timestamp`, `speaker`, `text`. This preserves complete logs for auditing and search.

## 7. Summarization & Skills Layer

- **Summarization Skill:** Once meeting ends, send the entire transcript to the LLM to generate a summary and minute-by-minute points. Use the **Gemini 3.1 Pro (Custom Tools)** model for this task (supports structured output and tool-calling) or the best available.
- **Prompt Design:** Craft a prompt that instructs: “Given the transcript below, output JSON with keys like `time_block`, `topic`, `action_items`, `decisions`, and `risks`. Each `time_block` should cover ~2–5 minutes with a title.” This fulfills the **Minutes-of-Meeting** format.
- **Action Item Extraction:** Instruct the model to identify action items (verbs like “will”, “shall”, etc.) and output as a JSON list.
- **Decision/Risk Detection:** Similarly, extract any decisions made or risks mentioned.
- **Structured Output:** Ensure the response is strict JSON or Markdown so we can format it nicely into the PDF later.

## 8. Tools Layer

Implement connectors to external services:

- **Slack Tool:** Use a Slack Incoming Webhook (URL from Slack app) to post messages/files. The app will send the summary PDF to a configured channel (e.g. executive channel). Format text with Markdown or Slack Blocks for clarity.
- **Discord Tool:** Similarly, use a Discord webhook URL to post the PDF link or attach file. (Discord webhook is an easy way to post without a bot user.)
- **Email Tool:** Use the Resend API (Resend recommended) to email attendees. Configure “From” and “to” via `.env`. Embed the PDF or link.
- **PDF Generator:** Use WeasyPrint to convert the final HTML/Markdown notes into a styled PDF. For example:
  ````python
  from weasyprint import HTML
  HTML('minutes.html').write_pdf('meeting_minutes.pdf')
  ```【18†L202-L207】. Note: ensure system libs (Cairo, Pango) are installed on the machine【18†L263-L270】.
  ````
- **Calendar/Invite Parsing (Optional):** If meeting was scheduled (Google Calendar), fetch attendee emails via Calendar API and automatically populate notification lists. Otherwise, allow manual input of emails.

## 9. Agent Orchestration Model

- **Master LLM:** Use `gemini-3.1-pro-preview-customtools` as the orchestrator for complex tasks. It will plan the workflow (e.g. sequence: transcribe → diarize → summarize → notify), handle retries, and choose which skill/tool to use. Sonnet 4.6 is ideal for building and coordinating agentic flows.
- **Tool-Calling:** Format LLM outputs so Sonnet can invoke our tools. E.g., a JSON payload that triggers `send_slack_message({"channel": ..., "file": ...})`.
- **Skill Definitions:** Define each cognitive skill as a function/prompt (e.g. `summarize_transcript`, `extract_actions`, `format_minutes`). Sonnet will call these in order.

## 10. Electron UI

- **Framework:** Use Electron to build a desktop UI with **HTML/CSS/JS**. Combine with a frontend library (e.g. React) for structure and Tailwind for styling. This yields a modern, professional interface.
- **Design:** Create a sleek dashboard with:
  - **Navigation:** Buttons to start/pause recording, enter meeting link, settings.
  - **Status Display:** Show current meeting info (platform, time, participants).
  - **Real-Time View:** Live transcript stream or speaker name highlighting.
  - **Controls:** Toggle for “Auto-Join Meeting” or “Test Meeting”.
  - **Visual Flair:** Use Tailwind-based components (FlyonUI/DaisyUI) for consistent styling. Include subtle animations (CSS transitions) for button hover, loading spinner while processing, and collapsing sections for each time block. A responsive layout ensures it looks good on all screens.
- **Testing Mode:** Add a special UI toggle (“Test Mode”) that allows the app to run through the phases without an actual meeting link (simulate with sample audio/text) for debugging.

## 11. Cross-Platform Build

- **Windows:** Use `electron-builder` to package into a single `.exe` or installer.
- **macOS:** Similarly create a `.app` (or `.dmg`) on a Mac (electron-builder can produce a Mac build only on macOS). Ensure the installer includes the BlackHole driver prerequisite notice.
- **Linux:** Generate an `.AppImage` or DEB via electron-builder.
- For building on CI (if needed), use Docker or services to cross-build (e.g., Travis CI or GitHub Actions with `electronuserland/builder:wine` can build Win on Linux).
- **Auto-Update:** Optionally configure auto-update channels via electron-builder’s update mechanism.

## 12. Security & Configuration

- **API Keys:** Store the ModelsLab key, Slack webhook, Discord webhook, and Resend key in a `.env` file. The app reads them securely (e.g. via `python-dotenv`). In production, use encrypted storage or OS keychain.
- **Encryption:** If saving transcripts, encrypt the DB or files at rest (AES or OS-level encryption).
- **Privacy:** Ensure the bot mutes mic by default in meetings and only records audio; alert users that recording is happening.
- **Error Handling:** Log all errors and, for network calls, implement retries/backoff.

## 13. Testing & Validation

- **Unit Tests:** For core logic (transcription, diarization, summarization prompt outputs).
- **Integration Tests:** Run a full meeting simulation: feed an audio file with known transcript, verify output PDF contains correct minutes and timeline.
- **End-to-End Tests:** Actually join a test Zoom/Meet session with dummy audio. Ensure audio capture, transcription, summarization, and notifications work in sequence.
- **UI Tests:** Verify toggles and manual link entry function (e.g. unit test Electron renderer or use manual QA).
- **Cross-OS Tests:** After packaging, install and run on Windows, Mac, and Linux machines to confirm functionality.

## 14. Project Workflow

1. **Phase 1 – Core Engine:** Audio capture & STT + diarization integration. Test raw transcript.
2. **Phase 2 – Summarization & MoM:** Integrate LLM calls for summaries and structure. Test JSON output.
3. **Phase 3 – Notification Tools:** Implement Slack/Discord/Resend. Test sending PDF.
4. **Phase 4 – UI & Integration:** Build Electron interface, connect to backend. Test complete flow.
5. **Phase 5 – Packaging & Deployment:** Package apps and perform final OS tests.
6. **Phase 6 – Final Testing:** Run through checklist to ensure all features work seamlessly.

At completion, Meetify will automatically **join meetings, transcribe, diarize, summarize, format notes, export PDF, and notify stakeholders** with no manual intervention, using the selected ModelsLab models and services.

Complete all code implementations, commit them. Do not stop until every feature above is working and tested. Ensure cross-platform builds succeed, and the UI is polished and modern. Provide any instructions needed (e.g. copy `.env` values) in the README.

## 15. Meeting Links

- Google Meet Link - https://meet.google.com/abu-nxey-xsj
- Zoom Meeting link - https://us04web.zoom.us/j/78487527128?pwd=ynbrSSbjbYB392YWyrnPVJaHMTdDND.1
- Webex Meeting Link - https://meet1643.webex.com/meet1643/j.php?MTID=med1e0f1ba89e0c0e12488b7de436cf2e
