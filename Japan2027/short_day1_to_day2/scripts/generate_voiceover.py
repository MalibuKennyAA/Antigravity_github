#!/usr/bin/env python3
"""
Generate Cantonese voiceover clips via edge-tts (zh-HK-WanLungNeural) for the
Day 1 Residence -> Day 2 Residence 4-leg route Short, with conservative silence
trimming, natural Short pacing, and timeline.json + captions.srt export.
"""
import asyncio
import json
import os
import subprocess
import sys

import edge_tts

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
AUDIO_DIR = os.path.join(BASE_DIR, "audio")
CLIPS_DIR = os.path.join(AUDIO_DIR, "clips")
os.makedirs(CLIPS_DIR, exist_ok=True)

VOICE = "zh-HK-WanLungNeural"
RATE = "+12%"


def fmt_hm_zh(minutes):
    m = int(round(minutes))
    h, r = divmod(m, 60)
    if h == 0:
        return f"{r}分鐘"
    if r == 0:
        return f"{h}小時"
    return f"{h}小時{r:02d}分"


def fmt_hm_en(minutes):
    m = int(round(minutes))
    h, r = divmod(m, 60)
    if h == 0:
        return f"{r}m"
    if r == 0:
        return f"{h}h"
    return f"{h}h {r:02d}m"


def probe_duration(path):
    return float(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", path,
    ], text=True).strip())


def polish_clip(in_mp3, out_mp3):
    subprocess.run([
        "ffmpeg", "-y", "-i", in_mp3,
        "-af",
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB:"
        "stop_periods=-1:stop_duration=0.22:stop_threshold=-38dB:stop_silence=0.14,"
        "areverse,silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB,areverse,"
        "atempo=1.18,adelay=65|65,apad=pad_dur=0.14",
        "-ar", "48000", "-ac", "1", "-c:a", "libmp3lame", "-b:a", "192k", out_mp3,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


async def synth_clip(text, out_path):
    raw_path = out_path.replace(".mp3", "_raw.mp3")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 4000:
        return probe_duration(out_path)
    last_err = None
    for attempt in range(8):
        try:
            comm = edge_tts.Communicate(text, VOICE, rate=RATE)
            await comm.save(raw_path)
            if os.path.exists(raw_path) and os.path.getsize(raw_path) > 2000:
                polish_clip(raw_path, out_path)
                os.remove(raw_path)
                return probe_duration(out_path)
        except Exception as e:
            last_err = e
            print(f"  TTS retry ({attempt+1}) for {os.path.basename(out_path)}: {e}", file=sys.stderr)
            await asyncio.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"Failed TTS for {out_path}: {last_err}")


def srt_time(sec):
    ms = int(round(sec * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


async def main():
    with open(os.path.join(DATA_DIR, "routes.json"), "r", encoding="utf-8") as f:
        rdata = json.load(f)

    l1, l2, l3, l4 = rdata["legs"]
    tot = rdata["totals"]

    script_beats = [
        {
            "id": "intro",
            "leg_idx": -1,
            "pad_before": 0.15,
            "pad_after": 0.25,
            "text": "日本德島Day 1住宿去Day 2住宿全攻略！由鮎喰川RV Park出發，穿越吉野川山谷直入大步危同祖谷溪！",
            "caption_zh": "Day 1 住宿 → Day 2 住宿｜德島美馬・大步危・祖谷溪真實路線",
            "caption_en": "Day 1 RV Park → Day 2 RV Stop · Mima, Oboke Gorge & Iya Valley",
        },
        {
            "id": "leg1",
            "leg_idx": 0,
            "pad_before": 0.15,
            "pad_after": 0.28,
            "text": f"第一段，由Day 1住宿鮎喰川綠洲出發，沿國道318號同吉野川北岸向西行，{l1['distance_km']:.1f}公里、揸車{fmt_hm_zh(l1['duration_min'])}到達美馬卯建房屋老街！",
            "caption_zh": f"第 1 段｜RV Park 鮎喰川綠洲 → 美馬 卯建老街（{l1['distance_km']:.1f}km・{fmt_hm_zh(l1['duration_min'])}）",
            "caption_en": f"Leg 1 · RV Park Akuigawa → Mima Udatsu Street ({l1['distance_km']:.1f} km · {fmt_hm_en(l1['duration_min'])})",
        },
        {
            "id": "leg2",
            "leg_idx": 1,
            "pad_before": 0.15,
            "pad_after": 0.28,
            "text": f"第二段，離開美馬接上德島自動車道，再轉國道32號沿峽谷前行，{l2['distance_km']:.1f}公里、{fmt_hm_zh(l2['duration_min'])}直達大步危峽谷遊覽船！",
            "caption_zh": f"第 2 段｜美馬 卯建老街 → 大步危峽谷遊覽船（{l2['distance_km']:.1f}km・{fmt_hm_zh(l2['duration_min'])}）",
            "caption_en": f"Leg 2 · Mima Udatsu → Oboke Gorge Boat via Tokushima Expwy ({l2['distance_km']:.1f} km · {fmt_hm_en(l2['duration_min'])})",
        },
        {
            "id": "leg3",
            "leg_idx": 2,
            "pad_before": 0.15,
            "pad_after": 0.28,
            "text": f"第三段，橫過大步危橋沿縣道45號蜿蜒上山入祖谷溪，只需{l3['distance_km']:.1f}公里、{fmt_hm_zh(l3['duration_min'])}就到秘境祖谷蔓橋！",
            "caption_zh": f"第 3 段｜大步危峽谷遊覽船 → 祖谷蔓橋（{l3['distance_km']:.1f}km・{fmt_hm_zh(l3['duration_min'])}）",
            "caption_en": f"Leg 3 · Oboke Gorge Boat → Iya Kazurabashi Vine Bridge ({l3['distance_km']:.1f} km · {fmt_hm_en(l3['duration_min'])})",
        },
        {
            "id": "leg4",
            "leg_idx": 3,
            "pad_before": 0.15,
            "pad_after": 0.28,
            "text": f"第四段，由祖谷蔓橋沿山路折返大步危，{l4['distance_km']:.1f}公里、{fmt_hm_zh(l4['duration_min'])}就抵達Day 2住宿：道之驛大步危Lapis Oboke！",
            "caption_zh": f"第 4 段｜祖谷蔓橋 → Day 2 住宿 道之驛大步危（{l4['distance_km']:.1f}km・{fmt_hm_zh(l4['duration_min'])}）",
            "caption_en": f"Leg 4 · Iya Kazurabashi → Day 2 Stay: Michi-no-Eki Oboke ({l4['distance_km']:.1f} km · {fmt_hm_en(l4['duration_min'])})",
        },
        {
            "id": "summary",
            "leg_idx": 4,
            "pad_before": 0.22,
            "pad_after": 1.40,
            "text": f"Day 1住宿去Day 2住宿四段真實車程，總距離{tot['total_distance_km']:.1f}公里，總揸車時間{fmt_hm_zh(tot['total_driving_min'])}！收藏路線，德島露營車輕鬆自駕！",
            "caption_zh": f"全日四段總計：{tot['total_distance_km']:.1f} km｜總駕車時間 {fmt_hm_zh(tot['total_driving_min'])}",
            "caption_en": f"All 4 Legs Total: {tot['total_distance_km']:.1f} km · Driving Time {fmt_hm_en(tot['total_driving_min'])}",
        },
    ]

    t_cursor = 0.0
    timeline_beats = []
    srt_lines = []
    for idx, b in enumerate(script_beats, start=1):
        clip_path = os.path.join(CLIPS_DIR, f"{idx:02d}_{b['id']}.mp3")
        dur = await synth_clip(b["text"], clip_path)
        start = round(t_cursor, 3)
        voice_start = round(start + b["pad_before"], 3)
        voice_end = round(voice_start + dur, 3)
        end = round(voice_end + b["pad_after"], 3)
        t_cursor = end
        timeline_beats.append({
            "id": b["id"],
            "leg_idx": b["leg_idx"],
            "start": start,
            "voice_start": voice_start,
            "voice_end": voice_end,
            "end": end,
            "duration": round(end - start, 3),
            "audio_file": clip_path,
            "text": b["text"],
            "caption_zh": b["caption_zh"],
            "caption_en": b["caption_en"],
        })
        srt_lines.append(f"{idx}\n{srt_time(voice_start)} --> {srt_time(voice_end)}\n{b['caption_zh']}\n{b['caption_en']}\n")
        print(f"  [{b['id']:8s}] {start:5.2f}s -> {end:5.2f}s (voice {dur:.2f}s)")

    tl = {
        "fps": 30,
        "width": 1080,
        "height": 1920,
        "total_duration": round(t_cursor, 3),
        "total_frames": int(round(t_cursor * 30)),
        "voice": VOICE,
        "beats": timeline_beats,
    }
    with open(os.path.join(AUDIO_DIR, "timeline.json"), "w", encoding="utf-8") as f:
        json.dump(tl, f, ensure_ascii=False, indent=2)
    with open(os.path.join(AUDIO_DIR, "captions.srt"), "w", encoding="utf-8") as f:
        f.write("\n".join(srt_lines))
    print(f"Generated timeline.json ({tl['total_duration']:.2f}s, {tl['total_frames']} frames @ 30fps)")


if __name__ == "__main__":
    asyncio.run(main())
