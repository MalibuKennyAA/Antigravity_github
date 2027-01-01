#!/usr/bin/env python3
"""
Mix Cantonese voiceover clips with a subtle Daylight Atlas ambient music bed
(-28 dB below voice RMS) and procedural SFX (camera glide whooshes, milestone
chimes, ferry wave shimmer, rail glide, and arrival chord).
Outputs audio/final_audio_master.m4a (48 kHz, stereo, AAC 192k).
"""
import json
import math
import os
import struct
import subprocess
import wave

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AUDIO_DIR = os.path.join(BASE_DIR, "audio")
TIMELINE_PATH = os.path.join(AUDIO_DIR, "timeline.json")
SR = 48000


def decode_to_mono_float(path):
    cmd = [
        "ffmpeg", "-y", "-i", path,
        "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1",
    ]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    n = len(res.stdout) // 4
    return list(struct.unpack(f"<{n}f", res.stdout))


def synthesize_ambient_bed(total_sec):
    """Warm, airy acoustic-atlas pad in D major / A major (gentle, non-intrusive)."""
    n = int(total_sec * SR)
    L = [0.0] * n
    R = [0.0] * n
    # Gentle chord progression every 6 seconds: Dmaj9 -> Bm7 -> Gmaj9 -> Asus4
    chords = [
        (146.83, 220.00, 293.66, 369.99, 440.00),  # D major
        (123.47, 185.00, 246.94, 293.66, 369.99),  # Bm7
        (196.00, 246.94, 293.66, 369.99, 440.00),  # Gmaj9
        (110.00, 164.81, 220.00, 293.66, 329.63),  # Asus4
    ]
    bar_sec = 6.0
    two_pi = 2.0 * math.pi
    for i in range(n):
        t = i / SR
        bar_idx = int(t / bar_sec) % len(chords)
        bar_pos = (t % bar_sec) / bar_sec
        # Smooth crossfade envelope per bar
        env = math.sin(math.pi * min(1.0, max(0.0, bar_pos))) ** 0.35
        # Soft overall fade-in/fade-out
        if t < 1.2:
            env *= t / 1.2
        elif t > total_sec - 2.0:
            env *= max(0.0, (total_sec - t) / 2.0)

        freqs = chords[bar_idx]
        sL = 0.0
        sR = 0.0
        for idx, f in enumerate(freqs):
            w = 0.28 if idx == 0 else (0.18 if idx < 3 else 0.10)
            detune = 1.0 + (0.0012 if idx % 2 == 0 else -0.0012)
            sL += w * math.sin(two_pi * f * t + idx * 0.7)
            sR += w * math.sin(two_pi * f * detune * t + idx * 1.1)
        # Subtle acoustic pulse (gentle marimba-like tick on 1.5s beat)
        beat_t = t % 1.5
        if beat_t < 0.25:
            p_env = math.exp(-beat_t * 18.0) * (1.0 - math.exp(-beat_t * 180.0))
            pf = freqs[(int(t / 1.5) % 3) + 2] * 2.0
            tick = 0.10 * p_env * math.sin(two_pi * pf * beat_t)
            sL += tick * 0.85
            sR += tick * 1.15
        L[i] = sL * env * 0.25
        R[i] = sR * env * 0.25
    return L, R


def add_chime(L, R, t_start, freq=880.0, amp=0.14, dur=0.45):
    i0 = int(t_start * SR)
    n_len = int(dur * SR)
    two_pi = 2.0 * math.pi
    for k in range(n_len):
        idx = i0 + k
        if idx < 0 or idx >= len(L):
            continue
        dt = k / SR
        env = math.exp(-dt * 9.0) * min(1.0, dt / 0.008)
        sig = amp * env * (0.7 * math.sin(two_pi * freq * dt) + 0.3 * math.sin(two_pi * freq * 1.5 * dt))
        L[idx] += sig
        R[idx] += sig


def add_whoosh(L, R, t_start, amp=0.07, dur=0.55):
    """Soft filtered air sweep for camera glides."""
    i0 = int(t_start * SR)
    n_len = int(dur * SR)
    two_pi = 2.0 * math.pi
    phase = 0.0
    for k in range(n_len):
        idx = i0 + k
        if idx < 0 or idx >= len(L):
            continue
        u = k / n_len
        env = math.sin(math.pi * u) ** 1.8
        freq = 180.0 + 340.0 * math.sin(math.pi * u)
        phase += two_pi * freq / SR
        sig = amp * env * (0.6 * math.sin(phase) + 0.4 * math.sin(phase * 0.5))
        L[idx] += sig * (1.1 - 0.2 * u)
        R[idx] += sig * (0.9 + 0.2 * u)


def add_ferry_horn(L, R, t_start, amp=0.08, dur=1.4):
    """Warm distant ship horn + soft ocean shimmer for Nankai Ferry crossing."""
    i0 = int(t_start * SR)
    n_len = int(dur * SR)
    two_pi = 2.0 * math.pi
    for k in range(n_len):
        idx = i0 + k
        if idx < 0 or idx >= len(L):
            continue
        dt = k / SR
        u = k / n_len
        env = math.sin(math.pi * u) ** 1.2
        sig = amp * env * (
            0.65 * math.sin(two_pi * 146.83 * dt) +
            0.25 * math.sin(two_pi * 220.0 * dt) +
            0.10 * math.sin(two_pi * 293.66 * dt)
        )
        L[idx] += sig
        R[idx] += sig


def add_arrival_chord(L, R, t_start, amp=0.14, dur=1.6):
    for f, off in [(587.33, 0.0), (739.99, 0.06), (880.0, 0.12), (1174.66, 0.18)]:
        add_chime(L, R, t_start + off, freq=f, amp=amp * 0.55, dur=dur - off)


def rms(buf):
    if not buf:
        return 1e-6
    return math.sqrt(sum(x * x for x in buf) / len(buf))


def main():
    with open(TIMELINE_PATH, "r", encoding="utf-8") as f:
        tl = json.load(f)

    total_sec = float(tl["total_duration"])
    n_total = int(math.ceil(total_sec * SR))
    voice_buf = [0.0] * n_total

    # Place voice clips
    voiced_samples = []
    for beat in tl["beats"]:
        clip = beat.get("audio_file")
        if not clip or not os.path.exists(clip):
            continue
        samples = decode_to_mono_float(clip)
        start_i = int(round(beat["voice_start"] * SR))
        for k, val in enumerate(samples):
            idx = start_i + k
            if 0 <= idx < n_total:
                voice_buf[idx] += val
                voiced_samples.append(val)

    v_rms = rms(voiced_samples) if voiced_samples else 0.12
    # Target voice RMS around -15 dBFS (~0.178) so master audio is crisp & loud
    v_gain = 0.18 / max(v_rms, 1e-5)
    for i in range(n_total):
        voice_buf[i] *= v_gain
    v_rms_norm = 0.18

    # Synthesize ambient bed strictly at -28 dB under voice RMS
    bedL, bedR = synthesize_ambient_bed(total_sec + 0.5)
    bedL = bedL[:n_total]
    bedR = bedR[:n_total]
    b_rms = rms(bedL)
    target_bed_rms = v_rms_norm * (10.0 ** (-28.0 / 20.0))
    b_gain = target_bed_rms / max(b_rms, 1e-6)

    outL = [voice_buf[i] + bedL[i] * b_gain for i in range(n_total)]
    outR = [voice_buf[i] + bedR[i] * b_gain for i in range(n_total)]

    # Procedural SFX aligned with timeline beats
    for beat in tl["beats"]:
        bid = beat["id"]
        t0 = beat["start"]
        if bid != "intro":
            add_whoosh(outL, outR, t0, amp=0.055, dur=0.5)
        if bid == "day1":
            add_ferry_horn(outL, outR, t0 + 2.4, amp=0.065, dur=1.4)
            add_chime(outL, outR, t0 + 0.25, freq=784.0, amp=0.09)
        elif bid in ("day2", "day3", "day4", "day5", "day6", "day7"):
            add_chime(outL, outR, t0 + 0.2, freq=880.0 + (int(bid[-1]) * 40), amp=0.085)
        elif bid == "summary":
            add_arrival_chord(outL, outR, t0 + 0.15, amp=0.12, dur=1.8)

    # Soft limiter to keep peak <= -1.0 dBFS (~0.89)
    peak = max(max(abs(x) for x in outL), max(abs(x) for x in outR), 1e-6)
    limit = 0.88
    if peak > limit:
        scale = limit / peak
        outL = [x * scale for x in outL]
        outR = [x * scale for x in outR]

    wav_path = os.path.join(AUDIO_DIR, "final_audio_master.wav")
    m4a_path = os.path.join(AUDIO_DIR, "final_audio_master.m4a")
    with wave.open(wav_path, "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        frames = bytearray(n_total * 4)
        for i in range(n_total):
            l_i = max(-32767, min(32767, int(round(outL[i] * 32767))))
            r_i = max(-32767, min(32767, int(round(outR[i] * 32767))))
            struct.pack_into("<hh", frames, i * 4, l_i, r_i)
        wf.writeframes(frames)

    subprocess.run([
        "ffmpeg", "-y", "-i", wav_path,
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR),
        m4a_path,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.remove(wav_path)
    print(f"Composed master audio: {m4a_path} ({total_sec:.2f}s, bed=-28dB under voice)")


if __name__ == "__main__":
    main()
