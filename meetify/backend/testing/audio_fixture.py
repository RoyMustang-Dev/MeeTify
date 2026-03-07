from __future__ import annotations

import json
import math
import wave
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np


@dataclass
class SegmentSpec:
    speaker: str
    text: str
    start: float
    end: float
    frequency_hz: float


def _render_segment(spec: SegmentSpec, sample_rate: int) -> np.ndarray:
    duration = max(0.0, spec.end - spec.start)
    t = np.linspace(0, duration, int(sample_rate * duration), endpoint=False)
    signal = 0.25 * np.sin(2 * np.pi * spec.frequency_hz * t)
    envelope = np.linspace(0.1, 1.0, signal.shape[0], endpoint=True)
    return (signal * envelope).astype(np.float32)


def generate_multi_speaker_fixture(output_dir: str | Path, sample_rate: int = 16000) -> Dict[str, object]:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    segments = [
        SegmentSpec("Speaker_A", "Good morning team, let's review the launch plan.", 0.0, 3.2, 220.0),
        SegmentSpec("Speaker_B", "I will finalize the release checklist by Friday.", 3.2, 6.7, 300.0),
        SegmentSpec("Speaker_A", "Decision recorded: ship the beta on Monday.", 6.7, 10.0, 250.0),
    ]

    total_duration = max(seg.end for seg in segments)
    total_samples = int(total_duration * sample_rate)
    timeline = np.zeros(total_samples, dtype=np.float32)

    for seg in segments:
        start_idx = int(seg.start * sample_rate)
        end_idx = int(seg.end * sample_rate)
        rendered = _render_segment(seg, sample_rate)
        timeline[start_idx:end_idx] += rendered[: end_idx - start_idx]

    timeline = np.clip(timeline, -1.0, 1.0)
    pcm = (timeline * 32767).astype(np.int16)

    wav_path = out_dir / "multi_speaker_fixture.wav"
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())

    manifest = {
        "sample_rate": sample_rate,
        "wav_path": str(wav_path),
        "segments": [asdict(s) for s in segments],
    }

    manifest_path = out_dir / "multi_speaker_fixture_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return manifest


def split_fixture_segments(
    wav_path: str | Path,
    manifest: Dict[str, object],
    output_dir: str | Path,
) -> List[Dict[str, object]]:
    wav_path = Path(wav_path)
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    sample_rate = int(manifest.get("sample_rate", 16000))
    segments = manifest.get("segments", [])

    with wave.open(str(wav_path), "rb") as wf:
        raw = wf.readframes(wf.getnframes())

    audio = np.frombuffer(raw, dtype=np.int16)

    results: List[Dict[str, object]] = []
    for index, segment in enumerate(segments, start=1):
        seg = dict(segment)
        start = float(seg["start"])
        end = float(seg["end"])
        start_idx = int(start * sample_rate)
        end_idx = int(end * sample_rate)
        seg_audio = audio[start_idx:end_idx]

        chunk_path = out_dir / f"chunk_{index:02d}.wav"
        with wave.open(str(chunk_path), "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(seg_audio.tobytes())

        # STT fallback reads sidecar text when remote transcription is unavailable.
        chunk_path.with_suffix(".txt").write_text(str(seg.get("text", "")), encoding="utf-8")

        results.append(
            {
                "index": index,
                "speaker": seg.get("speaker"),
                "text": seg.get("text"),
                "start": start,
                "end": end,
                "chunk_path": str(chunk_path),
            }
        )

    return results
