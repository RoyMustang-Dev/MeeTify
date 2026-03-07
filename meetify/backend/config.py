from __future__ import annotations

import os
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from dotenv import dotenv_values


BASE_DIR = Path(__file__).resolve().parents[1]  # meetify/
ROOT_DIR = BASE_DIR.parent


def _candidate_env_paths() -> List[Path]:
    # Priority:
    # 1) User-level runtime overrides
    # 2) Local meetify env files
    # 3) Repository env files
    # 4) Ancestor discovery (helps packaged apps launched from dist folders)
    candidates: List[Path] = []

    def add(path: Path) -> None:
        if path not in candidates:
            candidates.append(path)

    home = Path.home()
    user_overrides = [
        home / ".meetify" / ".env",
        home / ".meetify" / ".env.test",
        home / "Library" / "Application Support" / "meetify" / ".env",
        home / "Library" / "Application Support" / "meetify" / ".env.test",
    ]
    for path in user_overrides:
        add(path)

    base_files = [
        BASE_DIR / ".env.test",
        BASE_DIR / ".env",
        ROOT_DIR / ".env.test",
        ROOT_DIR / ".env",
    ]
    for path in base_files:
        add(path)

    # Discover nearby .env files above BASE_DIR (useful for packaged app paths).
    for parent in list(BASE_DIR.parents)[:10]:
        add(parent / ".env.test")
        add(parent / ".env")

    # Also inspect current working directory ancestry in case app cwd differs.
    try:
        cwd = Path.cwd().resolve()
        add(cwd / ".env.test")
        add(cwd / ".env")
        for parent in list(cwd.parents)[:10]:
            add(parent / ".env.test")
            add(parent / ".env")
    except Exception:
        pass

    return candidates


def load_env_sources() -> List[str]:
    loaded: List[str] = []
    for env_path in _candidate_env_paths():
        if env_path.exists():
            values = dotenv_values(env_path)
            for key, value in values.items():
                if value is None:
                    continue
                current = os.getenv(key)
                if current is None or current == "" or is_placeholder(current):
                    os.environ[key] = value
            loaded.append(str(env_path))

    # Keep aliases mirrored for legacy compatibility.
    if not os.getenv("MODELSLAB_API_KEY") and os.getenv("MODEL_SLAB_API_KEY"):
        os.environ["MODELSLAB_API_KEY"] = os.getenv("MODEL_SLAB_API_KEY", "")
    if not os.getenv("MODEL_SLAB_API_KEY") and os.getenv("MODELSLAB_API_KEY"):
        os.environ["MODEL_SLAB_API_KEY"] = os.getenv("MODELSLAB_API_KEY", "")

    return loaded


def env_snapshot() -> Dict[str, Dict[str, str]]:
    snapshot: Dict[str, Dict[str, str]] = {}
    for env_path in _candidate_env_paths():
        if env_path.exists():
            snapshot[str(env_path)] = dotenv_values(env_path)
    return snapshot


def pick_env(*names: str, default: Optional[str] = None) -> Optional[str]:
    for name in names:
        value = os.getenv(name)
        if value is not None and value != "":
            return value
    return default


_PLACEHOLDER_SNIPPETS = (
    "<paste",
    "<your",
    "test_key",
    "re_test_",
    "dummy",
    "example.com",
    "hooks.slack.com/services/test",
    "discord.com/api/webhooks/test",
)


def is_placeholder(value: Optional[str]) -> bool:
    if value is None:
        return True
    val = value.strip().strip('"').strip("'")
    if not val:
        return True
    lowered = val.lower()
    return any(token in lowered for token in _PLACEHOLDER_SNIPPETS)


@dataclass
class AppConfig:
    modelslab_api_key: Optional[str]
    slack_webhook_url: Optional[str]
    discord_webhook_url: Optional[str]
    resend_api_key: Optional[str]
    email_backend: Optional[str]
    email_from: Optional[str]
    email_to: Optional[str]
    email_from_fallback: Optional[str]
    smtp_host: Optional[str]
    smtp_port: int
    smtp_user: Optional[str]
    smtp_pass: Optional[str]
    smtp_from: Optional[str]
    smtp_to: Optional[str]
    smtp_tls: bool
    smtp_timeout_seconds: int
    hf_token: Optional[str]
    modelslab_chat_model: Optional[str]
    modelslab_chat_base_url: Optional[str]
    modelslab_chat_mode: Optional[str]
    app_port: int

    def as_dict(self) -> Dict[str, Optional[str]]:
        data = asdict(self)
        data["app_port"] = self.app_port
        return data


def load_app_config() -> AppConfig:
    load_env_sources()

    app_port_raw = pick_env("APP_PORT", default="5000") or "5000"
    try:
        app_port = int(app_port_raw)
    except ValueError:
        app_port = 5000

    smtp_port_raw = pick_env("SMTP_PORT", default="587") or "587"
    try:
        smtp_port = int(smtp_port_raw)
    except ValueError:
        smtp_port = 587

    smtp_tls_raw = (pick_env("SMTP_TLS", default="true") or "true").strip().lower()
    smtp_tls = smtp_tls_raw in {"1", "true", "yes", "on"}

    smtp_timeout_raw = pick_env("SMTP_TIMEOUT_SECONDS", default="20") or "20"
    try:
        smtp_timeout_seconds = int(smtp_timeout_raw)
    except ValueError:
        smtp_timeout_seconds = 20

    return AppConfig(
        modelslab_api_key=pick_env("MODELSLAB_API_KEY", "MODEL_SLAB_API_KEY"),
        slack_webhook_url=pick_env("SLACK_WEBHOOK_URL"),
        discord_webhook_url=pick_env("DISCORD_WEBHOOK_URL"),
        resend_api_key=pick_env("RESEND_API_KEY"),
        email_backend=pick_env("EMAIL_BACKEND", default="local_outbox"),
        email_from=pick_env("EMAIL_FROM"),
        email_to=pick_env("EMAIL_TO"),
        email_from_fallback=pick_env("EMAIL_FROM_FALLBACK", "TEST_SAFE_EMAIL_FROM"),
        smtp_host=pick_env("SMTP_HOST"),
        smtp_port=smtp_port,
        smtp_user=pick_env("SMTP_USER"),
        smtp_pass=pick_env("SMTP_PASS"),
        smtp_from=pick_env("SMTP_FROM", "EMAIL_FROM"),
        smtp_to=pick_env("SMTP_TO", "EMAIL_TO"),
        smtp_tls=smtp_tls,
        smtp_timeout_seconds=smtp_timeout_seconds,
        hf_token=pick_env("HF_TOKEN"),
        modelslab_chat_model=pick_env(
            "MODELSLAB_CHAT_MODEL",
            default="huihui-ai/Huihui-Qwen3-8B-abliterated-v2",
        ),
        modelslab_chat_base_url=pick_env("MODELSLAB_CHAT_BASE_URL"),
        modelslab_chat_mode=pick_env("MODELSLAB_CHAT_MODE", default="auto"),
        app_port=app_port,
    )


def required_env_report(skip_optional: Iterable[str] = ()) -> Dict[str, object]:
    cfg = load_app_config()
    optional = set(skip_optional)
    required_map: List[Tuple[str, Optional[str]]] = [
        ("MODELSLAB_API_KEY", cfg.modelslab_api_key),
        ("SLACK_WEBHOOK_URL", cfg.slack_webhook_url),
        ("DISCORD_WEBHOOK_URL", cfg.discord_webhook_url),
        ("EMAIL_FROM", cfg.email_from),
        ("EMAIL_TO", cfg.email_to),
        ("RESEND_API_KEY", cfg.resend_api_key),
    ]
    optional.add("RESEND_API_KEY")

    email_backend = (cfg.email_backend or "").strip().lower()
    smtp_required_backends = {
        "smtp",
        "smtp_only",
        "smtp_with_resend_fallback",
        "smtp_with_local_fallback",
    }
    if email_backend in smtp_required_backends:
        required_map.extend(
            [
                ("SMTP_HOST", cfg.smtp_host),
                ("SMTP_USER", cfg.smtp_user),
                ("SMTP_PASS", cfg.smtp_pass),
                ("SMTP_FROM", cfg.smtp_from),
                ("SMTP_TO", cfg.smtp_to),
            ]
        )

    entries = []
    has_error = False
    for name, value in required_map:
        is_optional = name in optional
        placeholder = is_placeholder(value)
        status = "PASS"
        if placeholder and not is_optional:
            status = "FAIL"
            has_error = True
        elif placeholder and is_optional:
            status = "SKIP"

        entries.append(
            {
                "name": name,
                "optional": is_optional,
                "present": bool(value),
                "placeholder": placeholder,
                "status": status,
            }
        )

    return {
        "ok": not has_error,
        "entries": entries,
        "loaded_env_files": load_env_sources(),
    }
