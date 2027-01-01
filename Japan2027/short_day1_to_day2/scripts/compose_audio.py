#!/usr/bin/env python3
"""
Compose master audio for Day 1 Residence -> Day 2 Residence Short:
Cantonese narration + subtle Daylight Atlas acoustic pad (-28 dB below voice RMS)
+ camera glide whooshes, waypoint chimes, and arrival chord.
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
    cmd = ["ffmpeg", "-y", "-i", path, "-ac", "1", "-ar", str(SR), "-f", "f32le", "pipe:1"]
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True)
    n = len(res.stdout) // 4
    return list(struct.unpack(f"<{n}f", res.stdout))


def synthesize_ambient_bed(total_sec):
    n = int(total_sec * SR)
    L, R = [0.0] * n, [0.0] * n
    # Warm mountain-valley progression: Gmaj9 -> Em7 -> Cmaj9 -> Dsus4
    chords = [
        (196.00, 246.94, 293.66, 369.99, 440.00),
        (164.81, 246.94, 293.66, 329.63, 392.00),
        (130.81, 196.00, 246.94, 293.66, 329.63),
        (146.83, 220.00, 293.66, 369.99, 440.00),
    ]
    bar_sec = 5.5
    two_pi = 2.0 * math.pi
    for i in range(n):
        t = i / SR
        bar_idx = int(t / bar_sec) % len(chords)
        bar_pos = (t % bar_sec) / bar_sec
        env = math.sin(math.pi * min(1.0, max(0.0, bar_pos))) ** 0.35
        if t < 1.0:
            env *= t / 1.0
        elif t > total_sec - 1.8:
            env *= max(0.0, (total_sec - t) / 1.8)
        freqs = chords[bar_idx]
        sL = sR = 0.0
        for idx, f in enumerate(freqs):
            w = 0.28 if idx == 0 else (0.18 if idx < 3 else 0.10)
            detune = 1.0 + (0.0012 if idx % 2 == 0 else -0.0012)
            sL += w * math.sin(two_pi * f * t + idx * 0.6)
            sR += w * math.sin(two_pi * f * detune * t + idx * 1.1)
        beat_t = t % 1.375
        if beat_t < 0.22:
            p_env = math.exp(-beat_t * 18.0) * (1.0 - math.exp(-beat_t * 180.0))
            pf = freqs[(int(t / 1.375) % 3) + 2] * 2.0
            tick = 0.10 * p_env * math.sin(two_pi * pf * beat_t)
            sL += tick * 0.85
            sR += tick * 1.15
        L[i] = sL * env * 0.25
        R[i] = sR * env * 0.25
    return L, R


def add_chime(L, R, t_start, freq=880.0, amp=0.11, dur=0.45):
    i0 = int(t_start * SR)
    n_len = int(dur * SR)
    two_pi = 2.0 * math.pi
    for k in range(n_len):
        idx = i0 + k
        if 0 <= idx < len(L):
            dt = k / SR
            env = math.exp(-dt * 9.0) * min(1.0, dt / 0.008)
            sig = amp * env * (0.7 * math.sin(two_pi * freq * dt) + 0.3 * math.sin(two_pi * freq * 1.5 * dt))
            L[idx] += sig
            R[idx] += sig


def add_whoosh(L, R, t_start, amp=0.055, dur=0.5):
    i0 = int(t_start * SR)
    n_len = int(dur * SR)
    two_pi = 2.0 * math.pi
    phase = 0.0
    for k in range(n_len):
        idx = i0 + k
        if 0 <= idx < len(L):
            u = k / n_len
            env = math.sin(math.pi * u) ** 1.8
            freq = 180.0 + 320.0 * math.sin(math.pi * u)
            phase += two_pi * freq / SR
            sig = amp * env * (0.6 * math.sin(phase) + 0.4 * math.sin(phase * 0.5))
            L[idx] += sig * (1.1 - 0.2 * u)
            R[idx] += sig * (0.9 + 0.2 * u)


def add_arrival_chord(L, R, t_start, amp=0.12, dur=1.6):
    for f, off in [(587.33, 0.0), (739.99, 0.06), (880.0, 0.12), (1174.66, 0.18)]:
        add_chime(L, R, t_start + off, freq=f, amp=amp * 0.55, dur=dur - off)


def rms(buf):
    return math.sqrt(sum(x * x for x in buf) / max(1, len(buf)))


def main():
    with open(TIMELINE_PATH, "r", encoding="utf-8") as f:
        tl = json.load(f)
    total_sec = float(tl["total_duration"])
    n_total = int(math.ceil(total_sec * SR))
    voice_buf = [0.0] * n_total
    voiced = []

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
                voiced.append(val)

    v_gain = 0.18 / max(rms(voiced) if voiced else 0.12, 1e-5)
    voice_buf = [x * v_gain for x in voice_buf]

    bedL, bedR = synthesize_ambient_bed(total_sec + 0.5)
    bedL, bedR = bedL[:n_total], bedR[:n_total]
    target_bed = 0.18 * (10.0 ** (-28.0 / 20.0))
    b_gain = target_bed / max(rms(bedL), 1e-6)

    outL = [voice_buf[i] + bedL[i] * b_gain for i in range(n_total)]
    outR = [voice_buf[i] + bedR[i] * b_gain for i in range(n_total)]

    for idx, beat in enumerate(tl["beats"]):
        t0 = beat["start"]
        if beat["id"] != "intro":
            add_whoosh(outL, outR, t0)
        if beat["id"].startswith("leg"):
            add_chime(outL, outR, t0 + 0.20, freq=820.0 + idx * 55, amp=0.085)
        elif beat["id"] == "summary":
            add_arrival_chord(outL, outR, t0 + 0.15)

    peak = max(max(abs(x) for x in outL), max(abs(x) for x in outR), 1e-6)
    if peak > 0.88:
        sc = 0.88 / peak
        outL = [x * sc for x in outL]
        outR = [x * sc for x in outR]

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
        "-c:a", "aac", "-b:a", "192k", "-ar", str(SR), m4a_path,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.remove(wav_path)
    print(f"Composed master audio: {m4a_path} ({total_sec:.2f}s, bed=-28dB under voice)")


if __name__ == "__main__":
    main()
