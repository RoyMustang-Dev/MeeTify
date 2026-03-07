# Meetify

Enterprise grade meeting notes taker, summarizer with proper "Minutes-of-Meeting" & sends automatic notifications over to Slack, Discord, & Email according to the configs available.

## Project Overview

Meetify is a desktop application built with Electron, React, and Python that records meetings, transcodes audio, performs speech-to-text with speaker diarization, generates meeting minutes using LLMs, and automatically distributes the summarized PDF to various channels.

## Comprehensive Key Features

- **Auto-Join/Manual Join**: Detects active meetings or allows joining via a provided link.
- **Audio Capture & STT**: High-accuracy local and microphone audio capture transcribed in chunks.
- **Speaker Diarization**: Intelligently segments and labels the transcript with the distinct speakers.
- **LLM Summarization**: Generates precise Minutes-of-Meeting (MoM) including topics, action items, and decisions.
- **Multi-Channel Delivery**: Distributes the final PDF MoM directly to Slack, Discord, and Email.

## Project Architecture

- **Frontend (UI)**: React + Tailwind CSS wrapped in an Electron application for native desktop capabilities.
- **Backend (Core Logic)**: Python scripts managing the audio recording, interfacing with STT APIs, and communicating with the LLM.
- **Database**: SQLite for local persistence of meeting segments and metadata.

## Technology Stack

- **Electron / React**: Frontend desktop shell and user interface building.
- **Python**: Backend orchestration and processing.
- **sounddevice / pyaudio**: Audio stream capture.
- **faster-whisper / ModelsLab**: Speech-to-text generation.
- **pyannote.audio**: Speaker Diarization logic.
- **WeasyPrint**: PDF generation from HTML templates.
- **Gemini (via ModelsLab)**: Large Language Model for MoM summarization.

## Installation & Usage

### Critical Prerequisites

1. Node.js (v18+) and npm.
2. Python (v3.10+).
3. macOS users: [BlackHole](https://existential.audio/blackhole/) virtual audio driver if system audio capture requires routing.
4. FFmpeg installed on your system.

### Phase A: Environment Setup

1. Clone the repository.
2. Ensure you have the `.env` file populated at `meetify/.env` with your API keys:
   - `MODEL_SLAB_API_KEY`
   - `SLACK_WEBHOOK_URL`
   - `DISCORD_WEBHOOK_URL`
   - `RESEND_API_KEY`

### Phase B: Zero-Friction Application Execution

To run the application in a production-like packaged manner:

1. Navigate to `meetify/ui/dist-electron/mac-arm64/` (or your respective OS folder).
2. Open the `MeeTify.app` executable. The Python backend server will automatically spawn in the background cleanly.

### Frontend + Backend Server Start-Ups (Development Mode)

If you wish to do development or testing:

1. **Backend**:
   ```bash
   cd meetify
   source env/bin/activate
   python -m backend.server 5000
   ```
2. **Frontend UI**:
   Open a new terminal:
   ```bash
   cd meetify/ui
   npm run dev
   ```
   Then run Electron:
   ```bash
   npm start
   ```

## Implementation Phases

### Phase 1: Setup

- Created the core project directory `meetify`.
- Initialized the Python virtual environment and installed core backend dependencies.
- Initialized the Electron and React frontend application in `meetify/ui`.
- Created the `.env` configuration file to manage API keys.

### Phase 2: Audio/STT

- Implemented `sounddevice` integration for mic/system audio loops.
- Integrated ModelsLab / Whisper endpoint logic for transcription.

### Phase 3: Speaker Diarization

- Integrated `pyannote.audio` for speaker labeling against transcript bounds.

### Phase 4: Transcription Storage

- Mapped SQLite tables mapping `meetings` -> `speakers` -> `transcripts`.

### Phase 5: Summarization and MoM Generation

- Prompt-engineered LLM parsing returning structured JSON outputs of Minutes of Meetings.

### Phase 6: Tool Integration

- Hooked external platforms via webhooks (Slack/Discord) and Resend (Email).
- Generated highly formatted PDFs representing the meeting minutes using `weasyprint`.

### Phase 7: Skills & Agent Logic

- Final orchestration via `skills.py` encapsulating audio streaming, LLM post-processing, and webhooks.

### Phase 8: Electron UI Development

- Built responsive UI using React and TailwindCSS.
- Visual elements for Auto-joining, live transcript reading, and status indicators.

### Phase 9: Packaging

- Built native desktop App (`.app`, `DMG`, `.exe`, `AppImage`) via `electron-builder`.

### Phase 10: Final Integration and Testing

- Verified successful backend service binding within the Electron frame.
- Reconciled OS-level dependencies like FFmpeg and pkg-config for Python audio packages.

## Operational Challenges & Advanced Resolutions

- **Python Native Build Dependencies**: Tools like `PyAV` and `weasyprint` rely heavily on complex C-libraries (`pkg-config`, `ffmpeg`, `glib`). Handled smoothly through Homebrew dependency management.
- **Electron Pathing**: Navigating child processes executing python binaries locally vs. in production inside `dist-electron`. Handled via proper resource bundling in `electron-builder` `extraResources`.
