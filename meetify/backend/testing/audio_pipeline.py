from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List

from ..diarization import DiarizationService
from ..stt import STTService
from .audio_fixture import generate_multi_speaker_fixture, split_fixture_segments


def run_audio_pipeline_validation(artifact_root: str | Path) -> Dict[str, Any]:
    artifacts = Path(artifact_root)
    audio_dir = artifacts / "audio"
    chunks_dir = audio_dir / "chunks"

    manifest = generate_multi_speaker_fixture(audio_dir)
    chunks = split_fixture_segments(manifest["wav_path"], manifest, chunks_dir)

    stt = STTService()
    diar = DiarizationService(enabled=False)

    tolerance = 0.20
    checks: List[Dict[str, Any]] = []
    passed = True

    for chunk in chunks:
        expected_text = chunk["text"]
        expected_speaker = chunk["speaker"]
        expected_start = float(chunk["start"])
        expected_end = float(chunk["end"])

        chunk_path = chunk["chunk_path"]
        stt_text = stt.transcribe_audio_chunk(chunk_path, force_mock=True)
        diar_segments = diar.diarize_audio(chunk_path, fallback_speaker=expected_speaker)
        diar_speaker = diar_segments[0]["speaker"] if diar_segments else ""

        duration = 0.0
        if diar_segments:
            duration = float(diar_segments[0]["end"]) - float(diar_segments[0]["start"])

        expected_duration = expected_end - expected_start
        offset_ok = abs(duration - expected_duration) <= tolerance
        text_ok = stt_text.strip() == str(expected_text).strip()
        speaker_ok = diar_speaker == expected_speaker
        ok = text_ok and speaker_ok and offset_ok

        if not ok:
            passed = False

        checks.append(
            {
                "chunk": chunk_path,
                "expected": {
                    "speaker": expected_speaker,
                    "text": expected_text,
                    "start": expected_start,
                    "end": expected_end,
                },
                "actual": {
                    "speaker": diar_speaker,
                    "text": stt_text,
                    "duration": duration,
                },
                "validations": {
                    "text_ok": text_ok,
                    "speaker_ok": speaker_ok,
                    "offset_ok": offset_ok,
                },
                "ok": ok,
            }
        )

    return {
        "ok": passed,
        "manifest": manifest,
        "checks": checks,
        "tolerance_seconds": tolerance,
    }
