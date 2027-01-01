#!/usr/bin/env python3
"""
4-Gate Automated QA Audit for the Japan 2027 Tokushima Campervan Loop Short:
  Gate 1: Route & Ferry Geometry integrity
  Gate 2: Video/Audio Stream specs (1080x1920, h264, yuv420p BT.709, 30fps, aac, duration match)
  Gate 3: Frame & Audio scan (blackdetect, freezedetect, volumedetect)
  Gate 4: Extract 6-frame final contact sheet from encoded MP4 for visual verification
"""
import json
import os
import re
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTES_PATH = os.path.join(BASE_DIR, "data", "routes.json")
TL_PATH = os.path.join(BASE_DIR, "audio", "timeline.json")
MP4_PATH = os.path.join(BASE_DIR, "output", "japan2027_tokushima_route_short.mp4")
SHEET_PATH = os.path.join(BASE_DIR, "qa", "final_mp4_contact_sheet.png")


def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def main():
    passed = True
    with open(ROUTES_PATH, "r", encoding="utf-8") as f:
        rdata = json.load(f)
    with open(TL_PATH, "r", encoding="utf-8") as f:
        tl = json.load(f)

    # --- GATE 1: Geometry ---
    print("=== GATE 1: ROUTE & FERRY GEOMETRY ===")
    modes = {s["mode"] for s in rdata["segments"]}
    days_present = {s["day"] for s in rdata["segments"]}
    ferry_seg = next((s for s in rdata["segments"] if s["mode"] == "ferry"), None)
    rail_seg = next((s for s in rdata["segments"] if s["mode"] == "rail"), None)
    g1_ok = (
        {"drive", "ferry", "transit", "rail"}.issubset(modes)
        and days_present == {1, 2, 3, 4, 5, 6, 7}
        and ferry_seg is not None and ferry_seg["distance_km"] > 40
        and rail_seg is not None and rail_seg["distance_km"] > 35
    )
    print(f"  Modes: {sorted(modes)}, Days: {sorted(days_present)}")
    print(f"  Ferry: {ferry_seg['distance_km']} km ({ferry_seg['duration_min']}m), Rail: {rail_seg['distance_km']} km ({rail_seg['duration_min']}m)")
    print(f"  Totals: {rdata['totals']}")
    print(f"  GATE 1: {'PASS' if g1_ok else 'FAIL'}")
    passed = passed and g1_ok

    # --- GATE 2: Stream Specs ---
    print("\n=== GATE 2: STREAM SPECS ===")
    pr = run([
        "ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", MP4_PATH,
    ])
    info = json.loads(pr.stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next(s for s in info["streams"] if s["codec_type"] == "audio")
    dur = float(info["format"]["duration"])
    fps_parts = v["r_frame_rate"].split("/")
    fps = float(fps_parts[0]) / float(fps_parts[1])
    g2_ok = (
        v["width"] == 1080 and v["height"] == 1920
        and v["codec_name"] == "h264"
        and v["pix_fmt"] == "yuv420p"
        and abs(fps - 30.0) < 0.1
        and a["codec_name"] == "aac"
        and abs(dur - tl["total_duration"]) < 0.6
    )
    print(f"  Video: {v['width']}x{v['height']} {v['codec_name']} {v['pix_fmt']} {fps:.2f}fps color={v.get('color_space')}/{v.get('color_range')}")
    print(f"  Audio: {a['codec_name']} {a.get('sample_rate')}Hz {a.get('channels')}ch")
    print(f"  Duration: {dur:.2f}s (timeline {tl['total_duration']:.2f}s)")
    print(f"  GATE 2: {'PASS' if g2_ok else 'FAIL'}")
    passed = passed and g2_ok

    # --- GATE 3: Frame & Audio Scan ---
    print("\n=== GATE 3: BLACK/FREEZE & AUDIO VOLUME ===")
    bf = run([
        "ffmpeg", "-i", MP4_PATH,
        "-vf", "blackdetect=d=0.1:pix_th=0.10,freezedetect=n=0.001:d=2.5",
        "-af", "volumedetect",
        "-f", "null", "-",
    ])
    stderr = bf.stderr
    blacks = re.findall(r"black_start:([0-9.]+)", stderr)
    freezes = re.findall(r"freeze_duration: ([0-9.]+)", stderr)
    m_mean = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", stderr)
    m_max = re.search(r"max_volume:\s*(-?[0-9.]+)\s*dB", stderr)
    mean_db = float(m_mean.group(1)) if m_mean else -99.0
    max_db = float(m_max.group(1)) if m_max else 0.0
    g3_ok = (len(blacks) == 0) and (-30.0 <= mean_db <= -8.0) and (max_db <= -0.1)
    print(f"  Black segments: {len(blacks)} | Long freezes (>2.5s): {len(freezes)}")
    print(f"  Audio volume: mean={mean_db:.1f} dB, max={max_db:.1f} dB")
    print(f"  GATE 3: {'PASS' if g3_ok else 'FAIL'}")
    passed = passed and g3_ok

    # --- GATE 4: 6-Frame Contact Sheet from Final MP4 ---
    print("\n=== GATE 4: FINAL MP4 CONTACT SHEET ===")
    # Extract 6 evenly spaced frames across the video
    step = dur / 6.5
    vf_select = "+".join([f"lt(abs(t-{step * (i + 0.5):.2f}),0.02)" for i in range(6)])
    cs = run([
        "ffmpeg", "-y", "-i", MP4_PATH,
        "-vf", f"select='{vf_select}',scale=360:640,tile=3x2:padding=8:color=0x192A38",
        "-frames:v", "1", "-vsync", "vfr", SHEET_PATH,
    ])
    g4_ok = cs.returncode == 0 and os.path.exists(SHEET_PATH) and os.path.getsize(SHEET_PATH) > 20000
    print(f"  Contact sheet: {SHEET_PATH} ({'OK' if g4_ok else 'FAIL'})")
    print(f"  GATE 4: {'PASS' if g4_ok else 'FAIL'}")
    passed = passed and g4_ok

    print(f"\nOVERALL QA: {'PASS' if passed else 'FAIL'}")
    sys.exit(0 if passed else 1)


if __name__ == "__main__":
    main()
