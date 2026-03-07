from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import load_app_config
from .modelslab_gateway import ModelslabGateway


PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


def detect_language(text: str) -> str:
    if any("\u0900" <= ch <= "\u097f" for ch in text):
        return "hi"
    return "en"


class LiveAssistantService:
    def __init__(self):
        cfg = load_app_config()
        self.gateway = ModelslabGateway(cfg)
        wake_phrases = os.getenv("MEETIFY_WAKE_PHRASES", "meetify,meeti fy,hey meetify")
        parsed_wake = [part.strip().lower() for part in wake_phrases.split(",") if part.strip()]

        self.config: Dict[str, Any] = {
            "name": "MeetiFy",
            "persona": "helpful professional female assistant",
            "prompt_version": "v1",
            "model_id": cfg.modelslab_chat_model or "ModelsLab/Llama-3.1-8b-Uncensored-Dare",
            "language_mode": "auto",
            "voice_output_enabled": False,
            "wake_phrase_required": os.getenv("MEETIFY_WAKE_PHRASE_REQUIRED", "false").lower() == "true",
            "wake_phrases": parsed_wake,
        }

        self.events: List[Dict[str, Any]] = []
        self.system_prompt = self._load_system_prompt(self.config["prompt_version"])
        self.fewshots = self._load_fewshots(self.config["prompt_version"])

    def _load_system_prompt(self, version: str) -> str:
        path = PROMPTS_DIR / f"meetify_live_assistant.system.{version}.md"
        if not path.exists():
            path = PROMPTS_DIR / "meetify_live_assistant.system.v1.md"
        return path.read_text(encoding="utf-8")

    def _load_fewshots(self, version: str) -> List[Dict[str, str]]:
        path = PROMPTS_DIR / f"meetify_live_assistant.fewshot.{version}.json"
        if not path.exists():
            path = PROMPTS_DIR / "meetify_live_assistant.fewshot.v1.json"
        payload = json.loads(path.read_text(encoding="utf-8"))
        messages: List[Dict[str, str]] = []
        for scenario in payload:
            for msg in scenario.get("messages", []):
                role = msg.get("role")
                content = msg.get("content")
                if role and content:
                    messages.append({"role": role, "content": content})
        return messages

    def update_config(self, updates: Dict[str, Any]) -> Dict[str, Any]:
        for key in (
            "name",
            "persona",
            "prompt_version",
            "model_id",
            "language_mode",
            "voice_output_enabled",
            "wake_phrase_required",
            "wake_phrases",
        ):
            if key in updates:
                self.config[key] = updates[key]

        self.system_prompt = self._load_system_prompt(self.config["prompt_version"])
        self.fewshots = self._load_fewshots(self.config["prompt_version"])
        return self.config

    def _record_event(self, event: Dict[str, Any]) -> None:
        self.events.append(event)
        self.events = self.events[-200:]

    def query(self, text: str, meeting_context: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        started = time.time()
        language = detect_language(text)
        lowered_text = text.lower()

        wake_phrase_required = bool(self.config.get("wake_phrase_required", False))
        wake_phrases = [str(item).lower() for item in self.config.get("wake_phrases", [])]
        
        # Clean text by removing basic punctuation to allow reliable matches ("MeetiFy," -> "meetify")
        clean_text = "".join([c for c in lowered_text if c.isalnum() or c.isspace()])
        
        wake_detected = any(phrase and phrase in clean_text for phrase in wake_phrases)
        if wake_phrase_required and not wake_detected:
            return {
                "assistant_name": self.config.get("name", "MeetiFy"),
                "language": language,
                "response": "Wake phrase not detected. Please start your request with MeetiFy.",
                "latency_ms": int((time.time() - started) * 1000),
                "model": None,
                "prompt_version": self.config.get("prompt_version"),
                "voice_output_enabled": bool(self.config.get("voice_output_enabled", False)),
                "wake_detected": False,
                "ignored": True,
            }

        context_blob = json.dumps(meeting_context or {}, ensure_ascii=False)
        user_msg = (
            f"User language: {language}.\n"
            f"Meeting context: {context_blob}\n"
            f"User query: {text}\n"
            "Respond in the same language as user. Provide only the final response."
        )

        messages: List[Dict[str, str]] = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self.fewshots)
        messages.append({"role": "user", "content": user_msg})

        response = self.gateway.chat_completion(
            messages=messages,
            model=self.config.get("model_id"),
            max_tokens=900,
            temperature=0.3,
        )

        reply = (response.get("content") or response.get("text") or "").strip()
        if not reply:
            raise RuntimeError("Assistant response was empty")

        result = {
            "assistant_name": self.config.get("name", "MeetiFy"),
            "language": language,
            "response": reply,
            "latency_ms": int((time.time() - started) * 1000),
            "model": response.get("model"),
            "prompt_version": self.config.get("prompt_version"),
            "voice_output_enabled": bool(self.config.get("voice_output_enabled", False)),
            "wake_detected": wake_detected,
            "ignored": False,
        }

        self._record_event(
            {
                "timestamp": int(time.time()),
                "query": text,
                "language": language,
                "response": reply,
                "latency_ms": result["latency_ms"],
                "model": result["model"],
            }
        )

        return result

    def get_events(self) -> List[Dict[str, Any]]:
        return list(self.events)
