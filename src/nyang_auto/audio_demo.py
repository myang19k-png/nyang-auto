"""Zero-dependency rhythmic synth-pop WAV generator for Step 1 testing.

In Step 2, ACE-Step 1.5 writes a full vocal + backing track WAV and sets
`audio.audio_path` in plan.json so this fallback is bypassed automatically.
"""

from __future__ import annotations

import math
import random
import struct
import wave
from pathlib import Path

SAMPLE_RATE = 44_100


def _soft_clip(sample: float) -> float:
    return math.tanh(sample)


def generate_demo_beat(
    output_path: Path,
    duration_sec: float,
    bpm: int = 124,
    root_hz: float = 261.63,
    seed: int = 42,
) -> Path:
    """Synthesize a clean stereo synth-pop beat synced to the given BPM."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rng = random.Random(seed)
    total_samples = int(duration_sec * SAMPLE_RATE)
    beat_sec = 60.0 / bpm
    # Classic upbeat pop progression (I - V - vi - IV) in semitones
    progression = (
        (0, 4, 7),    # I
        (7, 11, 14),  # V
        (9, 12, 16),  # vi
        (5, 9, 12),   # IV
    )

    frames = bytearray()
    for i in range(total_samples):
        t = i / SAMPLE_RATE
        beat_pos = t / beat_sec
        beat_idx = int(beat_pos)
        beat_phase = beat_pos - beat_idx
        sub_phase = (beat_pos * 2.0) % 1.0
        chord = progression[(beat_idx // 4) % len(progression)]

        # 1. Punchy 4-on-the-floor kick drum
        kick_env = math.exp(-beat_phase * 14.0)
        kick_freq = 48.0 + 110.0 * math.exp(-beat_phase * 28.0)
        kick = math.sin(2.0 * math.pi * kick_freq * beat_phase * beat_sec) * kick_env * 0.58

        # 2. Off-beat crisp hi-hat
        hat_phase = (beat_pos + 0.5) % 1.0
        hat_env = math.exp(-hat_phase * 48.0) if hat_phase < 0.25 else 0.0
        hat = (rng.uniform(-1.0, 1.0)) * hat_env * 0.14

        # 3. Snare clap on beats 2 & 4
        snare = 0.0
        if beat_idx % 2 == 1 and beat_phase < 0.35:
            snare_env = math.exp(-beat_phase * 20.0)
            snare_tone = math.sin(2.0 * math.pi * 190.0 * t) * 0.4
            snare = (rng.uniform(-1.0, 1.0) * 0.6 + snare_tone) * snare_env * 0.28

        # 4. Warm sidechained bassline
        bass_hz = (root_hz / 2.0) * (2.0 ** (chord[0] / 12.0))
        sidechain = min(1.0, beat_phase * 4.5)
        bass = math.sin(2.0 * math.pi * bass_hz * t) * 0.26 * sidechain

        # 5. Bright synth arpeggio pluck on 8th notes
        arp_semi = chord[int(beat_pos * 2.0) % len(chord)]
        arp_hz = root_hz * (2.0 ** (arp_semi / 12.0))
        arp_env = math.exp(-sub_phase * 9.0)
        arp = (
            math.sin(2.0 * math.pi * arp_hz * t) * 0.7
            + math.sin(2.0 * math.pi * arp_hz * 2.0 * t) * 0.3
        ) * arp_env * 0.22

        # Gentle fade-in / fade-out at edges
        fade = 1.0
        if t < 0.15:
            fade = t / 0.15
        elif t > duration_sec - 0.35:
            fade = max(0.0, (duration_sec - t) / 0.35)

        left = _soft_clip((kick + snare + bass + arp * 1.05 + hat * 0.9) * fade)
        right = _soft_clip((kick + snare + bass + arp * 0.95 + hat * 1.1) * fade)
        frames += struct.pack("<hh", int(left * 30_000), int(right * 30_000))

    with wave.open(str(output_path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SAMPLE_RATE)
        wf.writeframes(frames)

    return output_path
