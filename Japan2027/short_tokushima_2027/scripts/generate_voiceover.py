#!/usr/bin/env python3
"""
Generate Cantonese voiceover clips via edge-tts (zh-HK-WanLungNeural) with retry
loops, conservative silence trimming (>=60ms lead, >=120ms trail), and export
audio/timeline.json + audio/captions.srt aligned to routes.json stats.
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
RATE = "+10%"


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
    res = subprocess.run(
        [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", path,
        ],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, check=True,
    )
    return float(res.stdout.strip())


def conservative_trim(in_mp3, out_mp3):
    """Trim outer dead silence while preserving >=60ms lead and >=120ms trail."""
    # Detect silence edges via silencedetect, or use gentle silenceremove + apad
    # Use ffmpeg silenceremove on start/end with high threshold -45dB, then add 70ms lead & 150ms trail
    tmp_wav = out_mp3 + ".tmp.wav"
    subprocess.run([
        "ffmpeg", "-y", "-i", in_mp3,
        "-af",
        "silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB,"
        "areverse,silenceremove=start_periods=1:start_duration=0.02:start_threshold=-45dB,areverse,"
        "adelay=70|70,apad=pad_dur=0.15",
        "-ar", "48000", "-ac", "1", tmp_wav,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    subprocess.run([
        "ffmpeg", "-y", "-i", tmp_wav,
        "-c:a", "libmp3lame", "-b:a", "192k", out_mp3,
    ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    os.remove(tmp_wav)


async def synth_clip(text, out_path):
    raw_path = out_path.replace(".mp3", "_raw.mp3")
    if os.path.exists(out_path) and os.path.getsize(out_path) > 4000:
        return probe_duration(out_path)

    last_err = None
    for attempt in range(5):
        try:
            comm = edge_tts.Communicate(text, VOICE, rate=RATE)
            await comm.save(raw_path)
            if os.path.exists(raw_path) and os.path.getsize(raw_path) > 2000:
                conservative_trim(raw_path, out_path)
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

    days = {d["day"]: d for d in rdata["days"]}
    tot = rdata["totals"]

    d1, d2, d3, d4, d5, d6, d7 = (days[i] for i in range(1, 8))

    script_beats = [
        {
            "id": "intro",
            "day": 0,
            "pad_before": 0.25,
            "pad_after": 0.35,
            "text": "日本2027德島露營車七日環線！去程搭渡輪、回程過兩座跨海大橋，全程唔行回頭路！",
            "caption_zh": "日本 2027 德島露營車 7 日環線・全程不走回頭路",
            "caption_en": "Japan 2027 Tokushima 7-Day Campervan Loop — No Backtracking",
        },
        {
            "id": "day1",
            "day": 1,
            "pad_before": 0.25,
            "pad_after": 0.45,
            "text": f"Day 1，臨空城取露營車去和歌山港，再搭{fmt_hm_zh(d1['ferry_min'])}南海渡輪橫渡紀伊水道，落船去德島市登眉山睇夜景，全日{d1['total_km']:.1f}公里。",
            "caption_zh": f"Day 1｜臨空城→和歌山港→南海渡輪→德島市（{d1['total_km']:.1f}km・行車{fmt_hm_zh(d1['drive_min'])}＋渡輪{fmt_hm_zh(d1['ferry_min'])}）",
            "caption_en": f"Day 1 · Rinku → Wakayama → Nankai Ferry → Tokushima ({d1['total_km']:.1f} km · Drive {fmt_hm_en(d1['drive_min'])} + Ferry {fmt_hm_en(d1['ferry_min'])})",
        },
        {
            "id": "day2",
            "day": 2,
            "pad_before": 0.25,
            "pad_after": 0.35,
            "text": f"Day 2，由德島入山，行美馬卯建老街、坐大步危峽谷遊船同過祖谷蔓橋，全程{d2['total_km']:.1f}公里，揸車{fmt_hm_zh(d2['drive_min'])}。",
            "caption_zh": f"Day 2｜德島→美馬卯建老街→大步危→祖谷蔓橋（{d2['total_km']:.1f}km・揸車{fmt_hm_zh(d2['drive_min'])}）",
            "caption_en": f"Day 2 · Tokushima → Mima → Oboke Gorge → Iya Valley ({d2['total_km']:.1f} km · Drive {fmt_hm_en(d2['drive_min'])})",
        },
        {
            "id": "day3",
            "day": 3,
            "pad_before": 0.25,
            "pad_after": 0.35,
            "text": f"Day 3，穿過山谷去太平洋沿岸日和佐，參拜藥王寺、行大濱海岸同浸溫泉，全程{d3['total_km']:.1f}公里，車程{fmt_hm_zh(d3['drive_min'])}。",
            "caption_zh": f"Day 3｜大步危→藥王寺→日和佐太平洋海岸（{d3['total_km']:.1f}km・揸車{fmt_hm_zh(d3['drive_min'])}）",
            "caption_en": f"Day 3 · Oboke → Yakuoji Temple → Hiwasa Coast ({d3['total_km']:.1f} km · Drive {fmt_hm_en(d3['drive_min'])})",
        },
        {
            "id": "day4",
            "day": 4,
            "pad_before": 0.25,
            "pad_after": 0.35,
            "text": f"Day 4，沿東岸北上鳴門，行渦之道近距離睇鳴門漩渦，再參觀大塚國際美術館，{d4['total_km']:.1f}公里，車程{fmt_hm_zh(d4['drive_min'])}。",
            "caption_zh": f"Day 4｜日和佐→鳴門渦之道→大塚國際美術館（{d4['total_km']:.1f}km・揸車{fmt_hm_zh(d4['drive_min'])}）",
            "caption_en": f"Day 4 · Hiwasa → Naruto Whirlpools → Otsuka Museum ({d4['total_km']:.1f} km · Drive {fmt_hm_en(d4['drive_min'])})",
        },
        {
            "id": "day5",
            "day": 5,
            "pad_before": 0.25,
            "pad_after": 0.35,
            "text": f"Day 5，橫跨大鳴門橋經淡路島，再過明石海峽大橋返大阪還車逛道頓堀，{d5['total_km']:.1f}公里，車程{fmt_hm_zh(d5['drive_min'])}。",
            "caption_zh": f"Day 5｜鳴門→大鳴門橋→淡路島→明石大橋→大阪（{d5['total_km']:.1f}km・揸車{fmt_hm_zh(d5['drive_min'])}）",
            "caption_en": f"Day 5 · Naruto → Awaji Island → Akashi Bridge → Osaka ({d5['total_km']:.1f} km · Drive {fmt_hm_en(d5['drive_min'])})",
        },
        {
            "id": "day6",
            "day": 6,
            "pad_before": 0.20,
            "pad_after": 0.30,
            "text": f"Day 6，大阪市區全日遊，行大阪城同黑門市場掃街，市區交通約{fmt_hm_zh(d6['transit_min'])}，全日零揸車！",
            "caption_zh": f"Day 6｜大阪市區全日遊・大阪城・黑門市場（市區交通約{fmt_hm_zh(d6['transit_min'])}・0 駕車）",
            "caption_en": f"Day 6 · Osaka City Day · Castle & Kuromon Market ({d6['total_km']:.1f} km · Transit {fmt_hm_en(d6['transit_min'])} · No Driving)",
        },
        {
            "id": "day7",
            "day": 7,
            "pad_before": 0.20,
            "pad_after": 0.35,
            "text": f"Day 7，由難波搭南海機場快線，只需{d7['rail_min']}分鐘、{d7['total_km']:.1f}公里，輕鬆返到關西機場！",
            "caption_zh": f"Day 7｜大阪難波→關西國際機場・機場快線（{d7['total_km']:.1f}km・{d7['rail_min']}分鐘）",
            "caption_en": f"Day 7 · Osaka Namba → Kansai Airport Express ({d7['total_km']:.1f} km · Train {fmt_hm_en(d7['rail_min'])})",
        },
        {
            "id": "summary",
            "day": 8,
            "pad_before": 0.30,
            "pad_after": 1.60,
            "text": f"七日完整環線，總距離{tot['total_distance_km']:.0f}公里，總揸車{fmt_hm_zh(tot['driving_min'])}，連埋渡輪同列車總交通{fmt_hm_zh(tot['travelling_min'])}！收藏路線，2027出發！",
            "caption_zh": f"總距離 {tot['total_distance_km']:.1f} km｜駕車 {fmt_hm_zh(tot['driving_min'])}｜總交通 {fmt_hm_zh(tot['travelling_min'])}",
            "caption_en": f"Total {tot['total_distance_km']:.1f} km · Driving {fmt_hm_en(tot['driving_min'])} · Travelling {fmt_hm_en(tot['travelling_min'])}",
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
            "day": b["day"],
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

    print(f"\nGenerated timeline.json ({tl['total_duration']:.2f}s, {tl['total_frames']} frames @ 30fps)")


if __name__ == "__main__":
    asyncio.run(main())
