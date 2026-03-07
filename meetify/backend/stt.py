from __future__ import annotations

import os
from pathlib import Path
from typing import Optional

import requests

from .config import load_app_config


class STTService:
    def __init__(self):
        cfg = load_app_config()
        self.api_key = cfg.modelslab_api_key
        self.base_url = "https://modelslab.com/api/v6/voice/speech_to_text"
        self.allow_local_fallback = os.getenv("MEETIFY_STT_ALLOW_LOCAL_FALLBACK", "true").lower() == "true"
        self.local_model_id = os.getenv("MEETIFY_LOCAL_ASR_MODEL", "openai/whisper-tiny.en")
        self._local_asr = None
        self._local_asr_error: Optional[str] = None

    def _sidecar_transcript(self, file_path: str) -> str:
        sidecar = Path(file_path).with_suffix(".txt")
        if sidecar.exists():
            return sidecar.read_text(encoding="utf-8").strip()
        return ""

    def _resolve_audio_url(self, file_path: str) -> Optional[str]:
        # Direct URL input is supported by Modelslab speech_to_text contract.
        if file_path.startswith("http://") or file_path.startswith("https://"):
            return file_path

        # Optional mapping for environments where recordings are uploaded externally.
        base = os.getenv("MEETIFY_AUDIO_URL_BASE", "").strip()
        if base:
            filename = Path(file_path).name
            return f"{base.rstrip('/')}/{filename}"

        return None

    def _load_local_asr(self):
        if self._local_asr is not None:
            return self._local_asr
        if self._local_asr_error:
            raise RuntimeError(self._local_asr_error)

        try:
            from transformers import pipeline  # type: ignore

            os.environ.setdefault("HF_HUB_DISABLE_PROGRESS_BARS", "1")
            os.environ.setdefault("TRANSFORMERS_NO_ADVISORY_WARNINGS", "1")
            self._local_asr = pipeline("automatic-speech-recognition", model=self.local_model_id)
            return self._local_asr
        except Exception as exc:
            self._local_asr_error = (
                f"Local ASR fallback failed to initialize ({self.local_model_id}): {exc}"
            )
            raise RuntimeError(self._local_asr_error) from exc

    def _transcribe_local(self, file_path: str) -> str:
        asr = self._load_local_asr()
        generate_kwargs = {}
        if not self.local_model_id.endswith(".en"):
            generate_kwargs["language"] = "english"

        output = asr(file_path, generate_kwargs=generate_kwargs) if generate_kwargs else asr(file_path)
        if isinstance(output, dict) and isinstance(output.get("text"), str):
            return output["text"].strip()
        if isinstance(output, str):
            return output.strip()
        if isinstance(output, list) and len(output) > 0 and "text" in output[0]:
            return output[0]["text"].strip()
        raise RuntimeError(f"Unexpected local ASR response payload: {output}")

    def _transcribe_remote(self, source: str, is_local_file: bool = False) -> str:
        if is_local_file:
            data = {
                "key": self.api_key,
                "timestamp_level": "sentence",
                "language": "english"
            }
            with open(source, "rb") as f:
                response = requests.post(
                    self.base_url, 
                    data=data, 
                    files={"file": f}, 
                    timeout=90
                )
        else:
            payload = {
                "key": self.api_key,
                "audio_url": source,
                "timestamp_level": "sentence",
                "language": "english"
            }
            response = requests.post(self.base_url, json=payload, timeout=90)
            
        response.raise_for_status()
        data = response.json()
        if data.get("status") == "error":
            raise RuntimeError(f"Modelslab STT error: {data.get('message', '')}")

        # Handle common response variants.
        if isinstance(data.get("output"), str):
            return data["output"].strip()
        if isinstance(data.get("text"), str):
            return data["text"].strip()
        if isinstance(data.get("transcript"), str):
            return data["transcript"].strip()
        
        # New catch-all parsing for nested output string maps
        out = data.get("output")
        if isinstance(out, dict) and "text" in out:
            return str(out["text"]).strip()
        if isinstance(out, list) and len(out) > 0 and isinstance(out[0], str):
            return " ".join(out).strip()

        raise RuntimeError(f"Unexpected STT response payload: {data}")

    def transcribe_audio_chunk(self, file_path: str, force_mock: bool = False) -> str:
        print(f"Transcribing {file_path}...")

        if force_mock:
            text = self._sidecar_transcript(file_path)
            return text or "Simulated transcription (mock mode)."

        remote_error: Optional[str] = None

        if self.api_key:
            audio_url = self._resolve_audio_url(file_path)
            try:
                if audio_url:
                    remote_text = self._transcribe_remote(audio_url, is_local_file=False)
                else:
                    remote_text = self._transcribe_remote(file_path, is_local_file=True)
                    
                if remote_text:
                    return remote_text
                remote_error = "Modelslab STT returned empty transcript"
            except Exception as exc:
                remote_error = str(exc)
        else:
            remote_error = "MODELSLAB_API_KEY is not configured for STT"

        if not self.allow_local_fallback:
            raise RuntimeError(remote_error or "STT transcription failed")

        try:
            local_text = self._transcribe_local(file_path)
            if local_text:
                return local_text
            raise RuntimeError("Local ASR returned empty transcript")
        except Exception as local_exc:
            details = f"remote={remote_error or 'n/a'}; local={local_exc}"
            raise RuntimeError(f"STT transcription failed ({details})")


if __name__ == "__main__":
    service = STTService()
    print(f"STT initialized. base_url={service.base_url}")
