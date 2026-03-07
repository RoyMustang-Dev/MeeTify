from __future__ import annotations

import os
import wave
from pathlib import Path
from typing import Dict, List, Optional


class DiarizationService:
    def __init__(self, auth_token: Optional[str] = None, enabled: bool = False):
        self.auth_token = auth_token
        self.enabled = enabled
        self.pipeline = None
        self._pipeline_error: Optional[str] = None

    def _duration_seconds(self, file_path: str) -> float:
        try:
            with wave.open(file_path, "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate:
                    return float(frames) / float(rate)
        except Exception:
            pass
        return 0.0

    def _ensure_pipeline(self) -> bool:
        if self.pipeline:
            return True
        if not self.enabled:
            return False
        if self._pipeline_error:
            return False

        try:
            from pyannote.audio import Pipeline

            self.pipeline = Pipeline.from_pretrained(
                "pyannote/speaker-diarization-3.1",
                use_auth_token=self.auth_token,
            )
            return True
        except Exception as exc:
            self._pipeline_error = str(exc)
            print(f"Diarization pipeline unavailable, falling back to deterministic labels: {exc}")
            return False

    def diarize_audio(self, file_path: str, fallback_speaker: str = "Speaker_1") -> List[Dict[str, float]]:
        if self._ensure_pipeline():
            try:
                diarization = self.pipeline(file_path)
                segments: List[Dict[str, float]] = []
                for turn, _, speaker in diarization.itertracks(yield_label=True):
                    segments.append(
                        {
                            "speaker": str(speaker),
                            "start": float(turn.start),
                            "end": float(turn.end),
                        }
                    )
                if segments:
                    return segments
            except Exception as exc:
                print(f"Diarization runtime failed, using fallback labels: {exc}")

        duration = self._duration_seconds(file_path)
        return [
            {
                "speaker": fallback_speaker,
                "start": 0.0,
                "end": duration,
            }
        ]


if __name__ == "__main__":
    enabled = os.getenv("MEETIFY_ENABLE_DIARIZATION", "false").lower() == "true"
    ds = DiarizationService(auth_token=os.getenv("HF_TOKEN"), enabled=enabled)
    print(f"Diarization initialized. enabled={enabled}")
