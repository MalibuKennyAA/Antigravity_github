#!/usr/bin/env python3
"""4-Gate Automated QA Audit for Day 1 Residence -> Day 2 Residence Short."""
import json
import os
import re
import subprocess
import sys

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROUTES_PATH = os.path.join(BASE_DIR, "data", "routes.json")
TL_PATH = os.path.join(BASE_DIR, "audio", "timeline.json")
MP4_PATH = os.path.join(BASE_DIR, "output", "japan2027_day1_to_day2_short.mp4")
SHEET_PATH = os.path.join(BASE_DIR, "qa", "final_mp4_contact_sheet.png")


def run(cmd):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)


def main():
    passed = True
    with open(ROUTES_PATH, "r", encoding="utf-8") as f:
        rdata = json.load(f)
    with open(TL_PATH, "r", encoding="utf-8") as f:
        tl = json.load(f)

    print("=== GATE 1: 4-LEG ROUTE GEOMETRY ===")
    legs = rdata["legs"]
    g1_ok = len(legs) == 4 and all(l["distance_km"] > 5 and len(l["pts"]) >= 15 for l in legs)
    for l in legs:
        print(f"  {l['id']}: {l['distance_km']:5.1f} km | {l['duration_min']:2d}m | pts={len(l['pts']):4d} | {l['title_en']}")
    print(f"  Totals: {rdata['totals']}")
    print(f"  GATE 1: {'PASS' if g1_ok else 'FAIL'}")
    passed = passed and g1_ok

    print("\n=== GATE 2: STREAM SPECS ===")
    info = json.loads(run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", MP4_PATH]).stdout)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = next(s for s in info["streams"] if s["codec_type"] == "audio")
    dur = float(info["format"]["duration"])
    num, den = v["r_frame_rate"].split("/")
    fps = float(num) / float(den)
    g2_ok = (
        v["width"] == 1080 and v["height"] == 1920
        and v["codec_name"] == "h264" and v["pix_fmt"] == "yuv420p"
        and abs(fps - 30.0) < 0.1 and a["codec_name"] == "aac"
        and abs(dur - tl["total_duration"]) < 0.6
    )
    print(f"  Video: {v['width']}x{v['height']} {v['codec_name']} {v['pix_fmt']} {fps:.2f}fps color={v.get('color_space')}/{v.get('color_range')}")
    print(f"  Audio: {a['codec_name']} {a.get('sample_rate')}Hz {a.get('channels')}ch | Duration={dur:.2f}s (tl {tl['total_duration']:.2f}s)")
    print(f"  GATE 2: {'PASS' if g2_ok else 'FAIL'}")
    passed = passed and g2_ok

    print("\n=== GATE 3: BLACK/FREEZE & AUDIO VOLUME ===")
    bf = run([
        "ffmpeg", "-i", MP4_PATH,
        "-vf", "blackdetect=d=0.1:pix_th=0.10",
        "-af", "volumedetect", "-f", "null", "-",
    ])
    blacks = re.findall(r"black_start:([0-9.]+)", bf.stderr)
    mean_db = float(re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", bf.stderr).group(1))
    max_db = float(re.search(r"max_volume:\s*(-?[0-9.]+)\s*dB", bf.stderr).group(1))
    g3_ok = len(blacks) == 0 and (-30.0 <= mean_db <= -8.0) and (max_db <= -0.1)
    print(f"  Black segments: {len(blacks)} | Audio: mean={mean_db:.1f} dB, max={max_db:.1f} dB")
    print(f"  GATE 3: {'PASS' if g3_ok else 'FAIL'}")
    passed = passed and g3_ok

    print("\n=== GATE 4: FINAL MP4 CONTACT SHEET ===")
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
