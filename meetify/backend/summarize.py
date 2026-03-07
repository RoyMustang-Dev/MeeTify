from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List

from .config import load_app_config
from .modelslab_gateway import ModelslabGateway
from .schema import normalize_summary_payload


class SummarizationService:
    def __init__(self):
        cfg = load_app_config()
        self.gateway = ModelslabGateway(cfg)
        self.allow_local_fallback = str(os.environ.get("MEETIFY_ALLOW_LOCAL_FALLBACK", "false")).lower() == "true"

    def _local_summary(self, full_transcript_text: str) -> Dict[str, Any]:
        lines = [line.strip() for line in full_transcript_text.splitlines() if line.strip()]
        action_items: List[str] = []
        decisions: List[str] = []
        risks: List[str] = []

        for line in lines:
            lowered = line.lower()
            if any(token in lowered for token in ("will ", "todo", "action", "follow up", "follow-up")):
                action_items.append(line)
            if any(token in lowered for token in ("decision", "decided", "approved")):
                decisions.append(line)
            if any(token in lowered for token in ("risk", "blocker", "issue", "delay")):
                risks.append(line)

        time_blocks: List[Dict[str, Any]] = []
        chunk_size = 4
        for idx in range(0, len(lines), chunk_size):
            chunk = lines[idx : idx + chunk_size]
            block_id = idx // chunk_size + 1
            time_blocks.append(
                {
                    "time_block": f"Block {block_id}",
                    "topic": "Discussion",
                    "action_items": [c for c in chunk if c in action_items],
                    "decisions": [c for c in chunk if c in decisions],
                    "risks": [c for c in chunk if c in risks],
                }
            )

        summary_text = " ".join(lines[:6]) if lines else "No transcript content available."
        return {
            "time_blocks": time_blocks,
            "action_items": action_items,
            "decisions": decisions,
            "risks": risks,
            "summary_text": summary_text,
        }

    def _extract_json(self, text: str) -> Dict[str, Any] | None:
        content = (text or "").strip()
        if not content:
            return None

        try:
            maybe = json.loads(content)
            if isinstance(maybe, dict):
                return maybe
        except Exception:
            pass

        fence_match = re.search(r"```json\s*(\{[\s\S]*?\})\s*```", content, flags=re.IGNORECASE)
        if fence_match:
            try:
                return json.loads(fence_match.group(1))
            except Exception:
                pass

        start = content.find("{")
        end = content.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return None

        candidate = content[start : end + 1]
        try:
            return json.loads(candidate)
        except json.JSONDecodeError:
            return None

    def _repair_response_to_json(self, raw_text: str) -> Dict[str, Any] | None:
        repair_prompt = (
            "Convert the following meeting summary into STRICT JSON only with keys: "
            "time_blocks (array), action_items (array), decisions (array), risks (array), summary_text (string). "
            "Return JSON only.\n\n"
            f"Input:\n{raw_text}"
        )
        repaired = self.gateway.chat_completion(
            messages=[
                {
                    "role": "system",
                    "content": "You convert text into strict valid JSON objects. Return final JSON only.",
                },
                {"role": "user", "content": repair_prompt},
            ],
            max_tokens=1400,
            temperature=0,
        )
        return self._extract_json(repaired.get("text", ""))

    def summarize_transcript(self, full_transcript_text: str) -> Dict[str, Any]:
        system_prompt = (
            "You are a meeting minutes assistant. Return STRICT JSON only with keys: "
            "time_blocks (array), action_items (array), decisions (array), risks (array), summary_text (string). "
            "Each time_blocks item must include time_block, topic, action_items, decisions, risks. "
            "Do not include markdown or commentary."
        )

        user_prompt = f"Transcript:\n{full_transcript_text}"

        try:
            response = self.gateway.chat_completion(
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=1800,
                temperature=0.1,
            )
            raw_text = response.get("content") or response.get("reasoning_content") or response.get("text", "")
            parsed = self._extract_json(raw_text)
            if not parsed:
                parsed = self._repair_response_to_json(raw_text)
            if not parsed:
                raise RuntimeError("Modelslab summarization did not return parseable JSON")
            return normalize_summary_payload(parsed, transcript_text=full_transcript_text)
        except Exception as exc:
            if self.allow_local_fallback:
                print(f"Remote summarization failed; using local fallback because fallback is enabled: {exc}")
                return normalize_summary_payload(
                    self._local_summary(full_transcript_text),
                    transcript_text=full_transcript_text,
                )
            raise RuntimeError(f"Remote summarization failed (fallback disabled): {exc}")


if __name__ == "__main__":
    service = SummarizationService()
    result = service.summarize_transcript("[0.0s - 5.0s] Speaker_A: We will ship on Monday.")
    print(json.dumps(result, indent=2))
