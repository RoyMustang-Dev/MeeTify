from __future__ import annotations

import os
import threading
import time
import wave
from typing import Any, Dict, List, Optional

import numpy as np

from .audio_capture import AudioCapture
from .config import load_app_config
from .db import DatabaseService
from .diarization import DiarizationService
from .meeting_joiner import run_provider_join
from .notifications import NotificationService
from .pdf_gen import PDFGenerator
from .schema import normalize_summary_payload
from .stt import STTService
from .summarize import SummarizationService


class MeetifyAgent:
    def __init__(self):
        print("Initializing Meetify Agent...")
        cfg = load_app_config()

        self.db = DatabaseService()
        self.audio = AudioCapture()
        self.stt = STTService()

        diarization_enabled = os.getenv("MEETIFY_ENABLE_DIARIZATION", "false").lower() == "true"
        self.diarization = DiarizationService(auth_token=cfg.hf_token, enabled=diarization_enabled)

        self.summarizer = SummarizationService()
        self.pdf_gen = PDFGenerator()
        self.notifications = NotificationService()

        self.current_meeting_id: Optional[int] = None
        self.current_topic: Optional[str] = None
        self.current_link: Optional[str] = None
        self.current_join_method: Optional[str] = None

        self.state = "idle"  # idle | recording | processing
        self.ready = True
        self.enable_provider_join = os.getenv("MEETIFY_ENABLE_PROVIDER_JOIN", "false").lower() == "true"
        self.strict_provider_join = os.getenv("MEETIFY_STRICT_PROVIDER_JOIN", "false").lower() == "true"
        self.bot_display_name = os.getenv("MEETIFY_BOT_NAME", "MeetiFy")

        self._recording_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._simulate_mode = False
        self._simulation_lines: List[str] = []
        self._recording_error: Optional[str] = None
        self._join_result: Dict[str, Any] = {}

        self.last_summary: Optional[Dict[str, Any]] = None
        self.last_pdf_path: Optional[str] = None
        self.last_pdf_meta: Dict[str, Any] = {}
        self.last_notifications: Dict[str, Any] = {}
        self.last_transcript: str = ""

    def _build_simulated_lines(self, topic: str, meeting_link: Optional[str]) -> List[str]:
        provider = "Manual Meeting"
        if meeting_link:
            if "meet.google.com" in meeting_link:
                provider = "Google Meet"
            elif "zoom.us" in meeting_link:
                provider = "Zoom"
            elif "webex.com" in meeting_link:
                provider = "Webex"

        return [
            f"Connected to {provider} for topic '{topic}'.",
            "Action: Priya will share the launch checklist by EOD.",
            "Decision: Team agreed to publish the release on Monday.",
            "Risk: Integration testing could slip by one day.",
            "Action: Rahul will send follow-up notes to stakeholders.",
        ]

    def _write_wav_chunk(self, file_path: str, audio_data: np.ndarray) -> None:
        # Persist float32 PCM as 16-bit WAV without external dependencies.
        clipped = np.clip(audio_data, -1.0, 1.0)
        pcm16 = (clipped * 32767).astype(np.int16)
        channels = 1 if pcm16.ndim == 1 else int(pcm16.shape[1])
        with wave.open(file_path, "wb") as wav_file:
            wav_file.setnchannels(channels)
            wav_file.setsampwidth(2)
            wav_file.setframerate(self.audio.sample_rate)
            wav_file.writeframes(pcm16.tobytes())

    def start_meeting(
        self,
        topic: str = "Ad-hoc Meeting",
        join_method: str = "auto",
        meeting_link: Optional[str] = None,
        simulate: bool = False,
    ) -> int:
        if self.current_meeting_id:
            raise RuntimeError("A meeting is already in progress")

        self._simulate_mode = simulate or os.getenv("MEETIFY_FORCE_SIMULATION", "false").lower() == "true"
        self._join_result = {}

        should_attempt_join = self.strict_provider_join or self.enable_provider_join
        if meeting_link and join_method in {"link", "auto"} and not should_attempt_join:
            self._join_result = {"state": "skipped", "reason": "provider join worker disabled"}
        if meeting_link and join_method in {"link", "auto"} and not self._simulate_mode and should_attempt_join:
            join_artifacts = os.getenv("MEETIFY_JOIN_SCREENSHOT")
            join_result = run_provider_join(
                meeting_link,
                display_name=self.bot_display_name,
                screenshot_path=join_artifacts,
            )
            self._join_result = join_result

            join_state = (join_result or {}).get("state", "error")
            if self.strict_provider_join and join_state != "joined":
                raise RuntimeError(
                    f"Provider join failed in strict mode: {join_state} ({join_result.get('reason', 'no reason')})"
                )
            if join_state != "joined":
                self._recording_error = (
                    f"Provider join not fully confirmed ({join_state}). "
                    "Continuing with simulation-safe capture."
                )
                self._simulate_mode = True

        self.current_meeting_id = self.db.start_meeting(topic=topic)
        self.current_topic = topic
        self.current_link = meeting_link
        self.current_join_method = join_method
        self.state = "recording"

        self.last_summary = None
        self.last_pdf_path = None
        self.last_pdf_meta = {}
        self.last_notifications = {}
        self.last_transcript = ""

        self._stop_event.clear()
        self._recording_error = None
        self._simulation_lines = self._build_simulated_lines(topic, meeting_link)

        if not self._simulate_mode:
            try:
                self.audio.start_recording()
            except Exception as exc:
                self._simulate_mode = True
                self._recording_error = str(exc)
                print(f"Audio capture unavailable. Falling back to simulation mode: {exc}")

        self._recording_thread = threading.Thread(target=self._process_active_meeting, daemon=True)
        self._recording_thread.start()

        print(f"Meeting started: id={self.current_meeting_id}, topic={topic}, simulate={self._simulate_mode}")
        return self.current_meeting_id

    def stop_meeting(self) -> Dict[str, Any]:
        if not self.current_meeting_id:
            return {"ok": False, "error": "No active meeting."}

        meeting_id = self.current_meeting_id
        meeting_topic = self.current_topic or "Meetify Sync"
        full_transcript = ""
        result: Dict[str, Any]
        self.state = "processing"
        print("Stopping meeting capture...")
        self._stop_event.set()

        try:
            if not self._simulate_mode:
                try:
                    self.audio.stop_recording()
                except Exception as exc:
                    print(f"Error stopping audio stream: {exc}")

            if self._recording_thread:
                self._recording_thread.join(timeout=10)

            self.db.end_meeting(meeting_id)
            full_transcript = self.db.get_full_transcript(meeting_id).strip()

            if not full_transcript:
                if self._simulate_mode:
                    full_transcript = "\n".join(
                        f"[{idx * 2.0:.1f}s - {(idx + 1) * 2.0:.1f}s] Speaker_{(idx % 2) + 1}: {line}"
                        for idx, line in enumerate(self._simulation_lines)
                    )
                else:
                    raise RuntimeError(
                        "No transcript captured in live mode. Check microphone routing and STT configuration."
                    )

            self.last_transcript = full_transcript

            summary = self.summarizer.summarize_transcript(full_transcript)
            summary = normalize_summary_payload(summary, transcript_text=full_transcript)

            pdf_name = f"{meeting_topic.replace(' ', '_')}.pdf"
            pdf_path, pdf_meta = self.pdf_gen.generate_pdf(
                summary,
                meeting_topic=meeting_topic,
                file_name=pdf_name,
                return_meta=True,
            )

            message = f"Meeting minutes ready for '{meeting_topic}'."
            slack_result = self.notifications.notify_slack(message, pdf_path)
            discord_result = self.notifications.notify_discord(message, pdf_path)
            email_result = self.notifications.notify_email(
                recipient_email=None,
                subject=f"MoM: {meeting_topic}",
                html_content=f"<p>{summary.get('summary_text', '')}</p>",
                pdf_path=pdf_path,
            )

            self.last_summary = summary
            self.last_pdf_path = pdf_path
            self.last_pdf_meta = pdf_meta
            self.last_notifications = {
                "slack": slack_result,
                "discord": discord_result,
                "email": email_result,
            }

            result = {
                "ok": True,
                "summary": summary,
                "pdf_path": pdf_path,
                "pdf_meta": pdf_meta,
                "notifications": self.last_notifications,
                "transcript": full_transcript,
            }
        except Exception as exc:
            error_text = str(exc)
            print(f"Stop meeting post-processing failed: {error_text}")

            try:
                local_summary_builder = getattr(self.summarizer, "_local_summary", None)
                if callable(local_summary_builder):
                    recovered = local_summary_builder(full_transcript or "No transcript available.")
                else:
                    recovered = {}
                summary = normalize_summary_payload(recovered, transcript_text=full_transcript)
                summary["summary_text"] = (
                    f"{summary.get('summary_text', '')} "
                    f"(recovered with local summarization due remote error: {error_text})"
                ).strip()
            except Exception:
                summary = normalize_summary_payload({}, transcript_text=full_transcript)
                summary["summary_text"] = f"Summary recovery failed: {error_text}"

            pdf_name = f"{meeting_topic.replace(' ', '_')}.pdf"
            pdf_path, pdf_meta = self.pdf_gen.generate_pdf(
                summary,
                meeting_topic=meeting_topic,
                file_name=pdf_name,
                return_meta=True,
            )
            self.last_summary = summary
            self.last_pdf_path = pdf_path
            self.last_pdf_meta = pdf_meta
            self.last_notifications = {
                "slack": {"ok": False, "error": "not sent due post-processing failure"},
                "discord": {"ok": False, "error": "not sent due post-processing failure"},
                "email": {"ok": False, "error": "not sent due post-processing failure"},
            }
            self._recording_error = error_text

            result = {
                "ok": False,
                "error": error_text,
                "summary": summary,
                "pdf_path": pdf_path,
                "pdf_meta": pdf_meta,
                "notifications": self.last_notifications,
                "transcript": full_transcript,
            }
        finally:
            self.current_meeting_id = None
            self.current_topic = None
            self.current_link = None
            self.current_join_method = None
            self._simulate_mode = False
            self.state = "idle"

        return result

    def _process_active_meeting(self) -> None:
        if self._simulate_mode:
            for idx, line in enumerate(self._simulation_lines):
                if self._stop_event.is_set():
                    break
                speaker = f"Speaker_{(idx % 2) + 1}"
                self.db.add_transcript_chunk(
                    self.current_meeting_id,
                    speaker,
                    line,
                    start_offset=idx * 2.0,
                    end_offset=(idx + 1) * 2.0,
                )
                time.sleep(0.4)
            return

        chunk_count = 0
        last_chunk_error: Optional[str] = None
        while not self._stop_event.is_set():
            chunks = []
            start_time = time.time()
            for chunk in self.audio.get_audio_chunks():
                chunks.append(chunk)
                if time.time() - start_time >= 4.0 or self._stop_event.is_set():
                    break

            if not chunks:
                continue

            chunk_count += 1
            temp_filename = f"temp_chunk_{chunk_count}.wav"
            try:
                audio_data = np.concatenate(chunks, axis=0)
                self._write_wav_chunk(temp_filename, audio_data)

                transcript = self.stt.transcribe_audio_chunk(temp_filename)
                if transcript.strip():
                    diarization_segments = self.diarization.diarize_audio(
                        temp_filename,
                        fallback_speaker=f"Speaker_{(chunk_count % 2) + 1}",
                    )
                    primary_speaker = diarization_segments[0]["speaker"] if diarization_segments else "Speaker_1"
                    self.db.add_transcript_chunk(
                        self.current_meeting_id,
                        primary_speaker,
                        transcript,
                        start_offset=(chunk_count - 1) * 4.0,
                        end_offset=chunk_count * 4.0,
                    )
                    last_chunk_error = None
                    self._recording_error = None
            except Exception as exc:
                error_text = str(exc)
                if error_text != last_chunk_error:
                    print(f"Chunk processing failed: {error_text}")
                last_chunk_error = error_text
                self._recording_error = error_text
            finally:
                try:
                    os.remove(temp_filename)
                except OSError:
                    pass

    def get_run_state(self) -> Dict[str, Any]:
        return {
            "ready": self.ready,
            "state": self.state,
            "meeting_id": self.current_meeting_id,
            "topic": self.current_topic,
            "join_method": self.current_join_method,
            "meeting_link": self.current_link,
            "simulate_mode": self._simulate_mode,
            "recording_error": self._recording_error,
            "provider_join_result": self._join_result,
            "summary_ready": self.last_summary is not None,
            "pdf_ready": bool(self.last_pdf_path),
        }

    def get_latest_summary(self) -> Dict[str, Any]:
        return {
            "summary": self.last_summary,
            "transcript": self.last_transcript,
        }

    def get_latest_artifact(self) -> Dict[str, Any]:
        return {
            "pdf_path": self.last_pdf_path,
            "pdf_meta": self.last_pdf_meta,
            "notifications": self.last_notifications,
            "provider_join_result": self._join_result,
        }


if __name__ == "__main__":
    agent = MeetifyAgent()
    meeting_id = agent.start_meeting(topic="Smoke Test", simulate=True)
    print(f"started {meeting_id}")
    time.sleep(1)
    print(agent.stop_meeting())
