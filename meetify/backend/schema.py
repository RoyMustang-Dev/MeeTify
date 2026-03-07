from __future__ import annotations

from typing import Any, Dict, List, Tuple


SUMMARY_REQUIRED_KEYS = {
    "time_blocks": list,
    "action_items": list,
    "decisions": list,
    "risks": list,
    "summary_text": str,
}


def _to_list(value: Any) -> List[Any]:
    if isinstance(value, list):
        return value
    if value is None:
        return []
    return [value]


def normalize_summary_payload(payload: Dict[str, Any] | None, transcript_text: str = "") -> Dict[str, Any]:
    source = payload or {}

    time_blocks = _to_list(source.get("time_blocks"))

    # Aggregate top-level arrays; if missing, derive from time blocks.
    action_items = _to_list(source.get("action_items"))
    decisions = _to_list(source.get("decisions"))
    risks = _to_list(source.get("risks"))

    if not action_items:
        action_items.extend(_to_list(source.get("global_action_items")))
    for block in time_blocks:
        if not isinstance(block, dict):
            continue
        action_items.extend(_to_list(block.get("action_items")))
        decisions.extend(_to_list(block.get("decisions")))
        risks.extend(_to_list(block.get("risks")))

    # De-duplicate while preserving order.
    def dedupe(items: List[Any]) -> List[str]:
        out: List[str] = []
        seen = set()
        for item in items:
            text = str(item).strip()
            if not text:
                continue
            if text in seen:
                continue
            seen.add(text)
            out.append(text)
        return out

    action_items = dedupe(action_items)
    decisions = dedupe(decisions)
    risks = dedupe(risks)

    summary_text = str(
        source.get("summary_text")
        or source.get("overall_summary")
        or (transcript_text[:600] if transcript_text else "No summary generated.")
    ).strip()

    normalized_time_blocks: List[Dict[str, Any]] = []
    for idx, block in enumerate(time_blocks, start=1):
        if not isinstance(block, dict):
            continue
        normalized_time_blocks.append(
            {
                "time_block": str(block.get("time_block") or f"Block {idx}").strip(),
                "topic": str(block.get("topic") or "Discussion").strip(),
                "action_items": dedupe(_to_list(block.get("action_items"))),
                "decisions": dedupe(_to_list(block.get("decisions"))),
                "risks": dedupe(_to_list(block.get("risks"))),
            }
        )

    if not normalized_time_blocks:
        normalized_time_blocks = [
            {
                "time_block": "0:00 - 5:00",
                "topic": "Summary",
                "action_items": action_items,
                "decisions": decisions,
                "risks": risks,
            }
        ]

    return {
        "time_blocks": normalized_time_blocks,
        "action_items": action_items,
        "decisions": decisions,
        "risks": risks,
        "summary_text": summary_text,
        # Keep compatibility fields for existing consumers.
        "overall_summary": summary_text,
        "global_action_items": action_items,
    }


def validate_summary_payload(payload: Dict[str, Any]) -> Tuple[bool, List[str]]:
    errors: List[str] = []
    for key, expected_type in SUMMARY_REQUIRED_KEYS.items():
        if key not in payload:
            errors.append(f"Missing key: {key}")
            continue
        if not isinstance(payload[key], expected_type):
            errors.append(
                f"Invalid type for {key}: expected {expected_type.__name__}, got {type(payload[key]).__name__}"
            )

    for idx, block in enumerate(payload.get("time_blocks", []), start=1):
        if not isinstance(block, dict):
            errors.append(f"time_blocks[{idx}] is not an object")
            continue
        for field in ("time_block", "topic", "action_items", "decisions", "risks"):
            if field not in block:
                errors.append(f"time_blocks[{idx}] missing field: {field}")

    return (len(errors) == 0, errors)
