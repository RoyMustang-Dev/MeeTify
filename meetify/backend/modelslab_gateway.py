from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import requests

from .config import AppConfig, load_app_config


class ModelslabGateway:
    V7_CHAT_URL = "https://modelslab.com/api/v7/llm/chat/completions"
    UNCENSORED_CHAT_URL = "https://modelslab.com/api/uncensored-chat/v1/chat/completions"
    MAX_COMPLETION_TOKENS = 2000

    def __init__(self, config: Optional[AppConfig] = None):
        self.cfg = config or load_app_config()
        self.api_key = self.cfg.modelslab_api_key
        self.default_model = self.cfg.modelslab_chat_model or "Mistral-7B-Instruct-v0.1"
        self.chat_url_override = (self.cfg.modelslab_chat_base_url or "").strip() or None
        self.chat_mode = (self.cfg.modelslab_chat_mode or "auto").strip().lower()
        self._v7_disabled_for_runtime = False

    def _chat_headers(self, endpoint_name: str) -> Dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if endpoint_name == "uncensored":
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _chat_candidates(self) -> List[Tuple[str, str]]:
        if self.chat_url_override:
            return [("override", self.chat_url_override)]

        if self.chat_mode == "v7":
            return [("v7", self.V7_CHAT_URL)]
        if self.chat_mode == "uncensored":
            return [("uncensored", self.UNCENSORED_CHAT_URL)]

        return [
            ("uncensored", self.UNCENSORED_CHAT_URL),
        ]

    def _chat_request(self, endpoint_name: str, endpoint_url: str, payload: Dict[str, Any]) -> requests.Response:
        params = {"key": self.api_key} if endpoint_name == "v7" else None
        return requests.post(
            endpoint_url,
            headers=self._chat_headers(endpoint_name),
            params=params,
            json=payload,
            timeout=90,
        )

    def _response_json(self, response: requests.Response) -> Dict[str, Any]:
        try:
            body = response.json()
        except Exception as exc:
            snippet = response.text[:500].replace("\n", " ")
            raise RuntimeError(f"Modelslab chat returned non-JSON response: {exc}; body={snippet}")
        if not isinstance(body, dict):
            raise RuntimeError(f"Modelslab chat returned unexpected payload type: {type(body).__name__}")
        return body

    def _body_error(self, body: Dict[str, Any]) -> Optional[str]:
        if body.get("status") == "error":
            message = body.get("message")
            if isinstance(message, dict):
                message = str(message)
            if message:
                return str(message)
            nested = body.get("error")
            if isinstance(nested, dict) and nested.get("message"):
                return str(nested.get("message"))
            return "unknown API error"
        return None

    def _model_invalid_error(self, error_text: str) -> bool:
        lowered = (error_text or "").lower()
        return "model id is invalid" in lowered or "model field is required" in lowered

    def list_models(self) -> Dict[str, Any]:
        url = "https://modelslab.com/api/v7/models"
        response = requests.get(url, params={"key": self.api_key or ""}, timeout=20)
        text = response.text
        body: Dict[str, Any]
        try:
            body = response.json()
        except Exception:
            body = {"raw": text}

        models_ok = 200 <= response.status_code < 300 and body.get("status") != "error"
        return {
            "url": f"{url}?key=<redacted>",
            "models_endpoint_status": response.status_code,
            "models_endpoint_body": text[:4000],
            "models_endpoint_json": body,
            "models_endpoint_ok": models_ok,
        }

    def chat_completion(
        self,
        messages: List[Dict[str, str]],
        model: Optional[str] = None,
        max_tokens: int = 350,
        temperature: float = 0.2,
    ) -> Dict[str, Any]:
        if not self.api_key:
            raise RuntimeError("MODELSLAB_API_KEY is not configured")

        base_payload = {
            "model": model or self.default_model,
            "messages": messages,
            "max_tokens": min(int(max_tokens), self.MAX_COMPLETION_TOKENS),
            "temperature": temperature,
        }

        errors: List[str] = []

        for endpoint_name, endpoint_url in self._chat_candidates():
            payload = dict(base_payload)

            for attempt in range(2):
                response = self._chat_request(endpoint_name, endpoint_url, payload)
                text_snippet = response.text[:500].replace("\n", " ")

                if response.status_code >= 400:
                    errors.append(
                        f"{endpoint_name} HTTP {response.status_code}: {text_snippet}"
                    )
                    break

                body = self._response_json(response)
                body_error = self._body_error(body)
                if body_error:
                    errors.append(f"{endpoint_name} API error: {body_error}")
                    if attempt == 0 and self._model_invalid_error(body_error):
                        if endpoint_name == "v7":
                            self._v7_disabled_for_runtime = True
                        payload.pop("model", None)
                        continue
                    break

                choice = (body.get("choices") or [{}])[0]
                message = choice.get("message") or {}
                content = message.get("content")
                reasoning = message.get("reasoning_content")
                finish_reason = choice.get("finish_reason")

                # Some ModelsLab backends emit reasoning first; retry once with more tokens.
                if not content and reasoning and finish_reason == "length" and attempt == 0:
                    current_max = int(payload.get("max_tokens", max_tokens))
                    if current_max < self.MAX_COMPLETION_TOKENS:
                        payload["max_tokens"] = min(current_max * 2, self.MAX_COMPLETION_TOKENS)
                        continue

                text_out = content or reasoning or ""
                if not text_out:
                    errors.append(
                        f"{endpoint_name} returned empty completion payload: {text_snippet}"
                    )
                    break

                return {
                    "status_code": response.status_code,
                    "model": body.get("model"),
                    "raw": body,
                    "content": content,
                    "reasoning_content": reasoning,
                    "text": text_out,
                    "finish_reason": finish_reason,
                    "endpoint": endpoint_name,
                    "endpoint_url": endpoint_url,
                }

        raise RuntimeError(" | ".join(errors) if errors else "Modelslab chat request failed")

    def auth_probe(self) -> Dict[str, Any]:
        try:
            probe = self.chat_completion(
                messages=[{"role": "user", "content": "Reply with exactly OK."}],
                max_tokens=320,
                temperature=0,
            )
            text = (probe.get("content") or probe.get("reasoning_content") or "").strip()
            ok = bool(text)
            return {
                "chat_probe_status": probe.get("status_code"),
                "chat_probe_model": probe.get("model"),
                "chat_probe_ok": ok,
                "chat_probe_output": text[:500],
                "chat_probe_finish_reason": probe.get("finish_reason"),
                "chat_probe_endpoint": probe.get("endpoint"),
            }
        except Exception as exc:
            return {
                "chat_probe_status": None,
                "chat_probe_model": None,
                "chat_probe_ok": False,
                "chat_probe_output": None,
                "chat_probe_error": str(exc),
                "chat_probe_endpoint": None,
            }

    def build_health_report(self) -> Dict[str, Any]:
        report = self.list_models()
        probe = self.auth_probe()
        report.update(probe)
        report["final_auth_ok"] = bool(probe.get("chat_probe_ok"))
        return report
