import wave
import random
import numpy as np


def generate_soundtrack(duration: float, cut_times: list, out_path: str = "soundtrack.wav", sr: int = 44100):
    """
    $0 Procedural Cinematic Sound Engine for Cold Telemetry.
    Generates:
      - Dark minor-key ambient synth pad + sub-bass pulse (randomized key each run)
      - Opening cinematic bass drop at 0.0s
      - Subtle dark transition whooshes synced to every visual scene cut
    """
    total_samples = int((duration + 0.5) * sr)
    t = np.linspace(0, duration + 0.5, total_samples, endpoint=False)

    # Pick a dark root frequency (D1, C#1, C1, or B0) for variety across uploads
    root_hz = random.choice([36.71, 34.65, 32.70, 30.87])
    pulse_hz = random.uniform(0.35, 0.65)

    # 1. Deep sub-bass drone with slow breathing pulse
    lfo = 0.7 + 0.3 * np.sin(2 * np.pi * pulse_hz * t)
    sub = np.sin(2 * np.pi * root_hz * t) * 0.45 * lfo

    # 2. Dark minor atmospheric pad (root + minor third + fifth, slightly detuned)
    pad = (
        0.22 * np.sin(2 * np.pi * (root_hz * 2.0) * t)
        + 0.16 * np.sin(2 * np.pi * (root_hz * 2.004) * t)
        + 0.14 * np.sin(2 * np.pi * (root_hz * 2.378) * t)  # minor 3rd
        + 0.12 * np.sin(2 * np.pi * (root_hz * 3.0) * t)    # perfect 5th
    ) * (0.65 + 0.35 * np.sin(2 * np.pi * (pulse_hz * 0.5) * t + 1.1))

    mix = sub + pad

    # 3. Opening cinematic bass drop (0.0s -> 1.4s)
    drop_len = min(int(1.4 * sr), total_samples)
    td = np.linspace(0, drop_len / sr, drop_len, endpoint=False)
    drop_freq = 110.0 * np.exp(-3.2 * td) + 28.0
    drop_phase = 2 * np.pi * np.cumsum(drop_freq) / sr
    drop_env = np.exp(-2.8 * td)
    mix[:drop_len] += 0.65 * np.sin(drop_phase) * drop_env

    # 4. Subtle dark transition whooshes synced to scene cuts
    rng = np.random.default_rng()
    for cut_t in cut_times:
        if cut_t <= 0.5 or cut_t >= duration - 0.3:
            continue
        w_dur = 0.45
        w_len = int(w_dur * sr)
        start_idx = max(0, int((cut_t - w_dur * 0.6) * sr))
        end_idx = min(total_samples, start_idx + w_len)
        actual_len = end_idx - start_idx
        if actual_len < 100:
            continue

        tw = np.linspace(0, 1, actual_len, endpoint=False)
        env = np.sin(np.pi * tw) ** 2
        noise = rng.normal(0, 1, actual_len)
        # Smooth noise with moving average for a warm, dark swoosh
        kernel = np.ones(45) / 45.0
        warm_noise = np.convolve(noise, kernel, mode="same")
        mix[start_idx:end_idx] += 0.32 * warm_noise * env

    # 5. Clean fade-in (0.3s) and fade-out (0.8s)
    fade_in = min(int(0.3 * sr), total_samples)
    fade_out = min(int(0.8 * sr), total_samples)
    mix[:fade_in] *= np.linspace(0, 1, fade_in)
    mix[-fade_out:] *= np.linspace(1, 0, fade_out)

    # Normalize safely to prevent clipping
    peak = np.max(np.abs(mix)) or 1.0
    mix = (mix / peak) * 0.85

    pcm = (mix * 32767).astype(np.int16)
    with wave.open(out_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(pcm.tobytes())

    return out_path
