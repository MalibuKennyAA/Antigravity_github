#!/usr/bin/env python3
"""
Fetch genuine OpenStreetMap coastlines, roads, Nankai Ferry sea track,
Nankai Rapi:t Airport Express rail track, and OSRM real vehicle routes
for the Japan 2027 Tokushima Campervan Loop (Days 1-7).
"""
import json
import math
import os
import sys
import time
import urllib.parse
import urllib.request

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

HEADERS = {
    "User-Agent": "Japan2027TokushimaShort/1.0 (antigravity-local)",
    "Accept": "application/json",
}

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

# Verified OSM coordinates (lat, lon)
STOPS = {
    "rinku":            (34.410764, 135.297788),
    "wakayama_port":    (34.217601, 135.144104),
    "tokushima_port":   (34.056608, 134.583299),
    "awa_odori":        (34.070151, 134.545018),
    "akuigawa":         (34.079624, 134.512966),
    "mima_udatsu":      (34.067219, 134.146751),
    "oboke_boat":       (33.883966, 133.759576),
    "iya_kazura":       (33.875094, 133.835422),
    "michinoeki_oboke": (33.881078, 133.760096),
    "yakuoji":          (33.732297, 134.527592),
    "ohama_beach":      (33.734173, 134.541363),
    "shiroi_todai":     (33.737171, 134.544881),
    "michinoeki_hiwasa":(33.729912, 134.530137),
    "uzunomichi":       (34.236179, 134.642107),
    "otsuka_museum":    (34.232579, 134.637537),
    "aratae_naruto":    (34.190921, 134.608144),
    "michinoeki_awaji": (34.601162, 135.009084),
    "dotonbori":        (34.669031, 135.501572),
    "osaka_castle":     (34.687183, 135.525396),
    "kuromon":          (34.666699, 135.507051),
    "nankai_namba":     (34.663663, 135.501775),
    "kix":              (34.435797, 135.243541),
}

# Generous bounding box for coastline stitching (south, west, north, east)
COAST_BBOX = (33.25, 133.15, 35.15, 136.05)
ROAD_BBOX  = (33.55, 133.55, 34.85, 135.75)


def haversine_km(lon1, lat1, lon2, lat2):
    R = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))


def path_length_km(pts):
    """pts: list of [lon, lat]"""
    total = 0.0
    for i in range(1, len(pts)):
        total += haversine_km(pts[i - 1][0], pts[i - 1][1], pts[i][0], pts[i][1])
    return total


def dp_simplify(pts, eps):
    """Douglas-Peucker simplification for [[lon, lat], ...]."""
    if len(pts) <= 2:
        return pts
    # iterative stack version to avoid recursion limits
    keep = [False] * len(pts)
    keep[0] = True
    keep[-1] = True
    stack = [(0, len(pts) - 1)]
    eps2 = eps * eps
    while stack:
        i0, i1 = stack.pop()
        x0, y0 = pts[i0]
        x1, y1 = pts[i1]
        dx, dy = x1 - x0, y1 - y0
        denom = dx * dx + dy * dy
        max_d2 = -1.0
        idx = -1
        for i in range(i0 + 1, i1):
            px, py = pts[i]
            if denom == 0:
                d2 = (px - x0) ** 2 + (py - y0) ** 2
            else:
                t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / denom))
                projx = x0 + t * dx
                projy = y0 + t * dy
                d2 = (px - projx) ** 2 + (py - projy) ** 2
            if d2 > max_d2:
                max_d2 = d2
                idx = i
        if max_d2 > eps2 and idx != -1:
            keep[idx] = True
            stack.append((i0, idx))
            stack.append((idx, i1))
    return [pts[i] for i in range(len(pts)) if keep[i]]


def overpass_query(query, timeout=90):
    last_err = None
    for url in OVERPASS_URLS:
        for attempt in range(3):
            try:
                req = urllib.request.Request(
                    url,
                    data=urllib.parse.urlencode({"data": query}).encode("utf-8"),
                    headers=HEADERS,
                )
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            except Exception as e:
                last_err = e
                print(f"  Overpass retry ({url}, attempt {attempt+1}): {e}", file=sys.stderr)
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Overpass failed: {last_err}")


def osrm_route(stop_keys):
    """Fetch full driving route via OSRM for a sequence of stop keys."""
    coords = ";".join(f"{STOPS[k][1]:.6f},{STOPS[k][0]:.6f}" for k in stop_keys)
    url = f"https://router.project-osrm.org/route/v1/driving/{coords}?overview=full&geometries=geojson&steps=true"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("code") != "Ok":
                raise RuntimeError(f"OSRM error: {data}")
            route = data["routes"][0]
            pts = route["geometry"]["coordinates"]  # [[lon, lat], ...]
            dist_km = route["distance"] / 1000.0
            dur_min = route["duration"] / 60.0
            roads = []
            for leg in route["legs"]:
                for step in leg["steps"]:
                    nm = (step.get("name") or step.get("ref") or "").strip()
                    if nm and (not roads or roads[-1] != nm):
                        roads.append(nm)
            return pts, dist_km, dur_min, roads
        except Exception as e:
            print(f"  OSRM retry ({attempt+1}): {e}", file=sys.stderr)
            time.sleep(2)
    raise RuntimeError(f"OSRM failed for {stop_keys}")


def fetch_nankai_ferry():
    """Fetch actual OSM way 42975873 (Nankai Ferry: Wakayama Port -> Tokushima Port)."""
    q = "[out:json][timeout:30]; way(42975873); out body; >; out skel qt;"
    data = overpass_query(q)
    nodes = {e["id"]: [e["lon"], e["lat"]] for e in data["elements"] if e["type"] == "node"}
    way = next(e for e in data["elements"] if e["type"] == "way")
    pts = [nodes[nid] for nid in way["nodes"] if nid in nodes]
    # Way goes Tokushima -> Wakayama; reverse so it starts near Wakayama Port
    d_start = haversine_km(pts[0][0], pts[0][1], STOPS["wakayama_port"][1], STOPS["wakayama_port"][0])
    d_end = haversine_km(pts[-1][0], pts[-1][1], STOPS["wakayama_port"][1], STOPS["wakayama_port"][0])
    if d_end < d_start:
        pts.reverse()
    dist_km = path_length_km(pts)
    # Official Nankai Ferry crossing duration: ~2h 10m (130 min)
    # (OSM relation 17812376 lists 02:15; official Nankai timetable is 2h05m-2h15m -> 130 min)
    dur_min = 130.0
    return pts, dist_km, dur_min


def fetch_nankai_rapit_rail():
    """Fetch actual OSM relation 10386551 (Nankai Express Rapi:t Namba -> KIX)."""
    q = "[out:json][timeout:40]; relation(10386551); out body; >; out skel qt;"
    data = overpass_query(q)
    nodes = {e["id"]: [e["lon"], e["lat"]] for e in data["elements"] if e["type"] == "node"}
    ways = {e["id"]: e["nodes"] for e in data["elements"] if e["type"] == "way"}
    rel = next(e for e in data["elements"] if e["type"] == "relation")

    # Stitch railway way members in order
    way_ids = [m["ref"] for m in rel["members"] if m["type"] == "way" and m["ref"] in ways and m.get("role", "") == ""]
    stitched = []
    for wid in way_ids:
        wnodes = ways[wid]
        if not wnodes:
            continue
        if not stitched:
            stitched = list(wnodes)
        else:
            if wnodes[0] == stitched[-1]:
                stitched.extend(wnodes[1:])
            elif wnodes[-1] == stitched[-1]:
                stitched.extend(list(reversed(wnodes))[1:])
            elif wnodes[0] == stitched[0]:
                stitched = list(reversed(wnodes))[:-1] + stitched
            elif wnodes[-1] == stitched[0]:
                stitched = wnodes[:-1] + stitched
            else:
                # find closest orientation
                p_prev = nodes[stitched[-1]]
                p_a, p_b = nodes[wnodes[0]], nodes[wnodes[-1]]
                if haversine_km(p_prev[0], p_prev[1], p_a[0], p_a[1]) <= haversine_km(p_prev[0], p_prev[1], p_b[0], p_b[1]):
                    stitched.extend(wnodes)
                else:
                    stitched.extend(list(reversed(wnodes)))
    pts = [nodes[nid] for nid in stitched if nid in nodes]
    # Ensure direction Namba -> KIX
    if haversine_km(pts[0][0], pts[0][1], STOPS["nankai_namba"][1], STOPS["nankai_namba"][0]) > \
       haversine_km(pts[-1][0], pts[-1][1], STOPS["nankai_namba"][1], STOPS["nankai_namba"][0]):
        pts.reverse()
    pts = dp_simplify(pts, 0.00015)
    dist_km = path_length_km(pts)
    dur_min = 37.0  # Official Nankai Rapi:t Express (OSM tag duration=37)
    return pts, dist_km, dur_min


def densify_polyline(pts, max_step_km=0.6):
    """Ensure smooth interpolation along long straight ferry/bridge segments."""
    out = [pts[0]]
    for i in range(1, len(pts)):
        x0, y0 = pts[i - 1]
        x1, y1 = pts[i]
        d = haversine_km(x0, y0, x1, y1)
        if d > max_step_km:
            steps = int(math.ceil(d / max_step_km))
            for s in range(1, steps + 1):
                t = s / steps
                out.append([x0 + (x1 - x0) * t, y0 + (y1 - y0) * t])
        else:
            out.append([x1, y1])
    return out


def build_routes():
    print("Fetching real routes (OSRM + OSM Ferry + OSM Rail)...")
    # Day 1: Rinku -> Wakayama Port (drive), Wakayama Port -> Tokushima Port (Nankai Ferry), Tokushima Port -> Awa Odori -> Akuigawa (drive)
    d1a_pts, d1a_km, d1a_min, d1a_roads = osrm_route(["rinku", "wakayama_port"])
    time.sleep(0.6)
    d1f_pts, d1f_km, d1f_min = fetch_nankai_ferry()
    d1f_pts = densify_polyline(d1f_pts, 0.5)
    time.sleep(0.6)
    d1b_pts, d1b_km, d1b_min, d1b_roads = osrm_route(["tokushima_port", "awa_odori", "akuigawa"])
    time.sleep(0.6)

    # Day 2: Akuigawa -> Mima Udatsu -> Oboke Gorge Boat -> Iya Kazurabashi -> Michi-no-Eki Oboke
    d2_pts, d2_km, d2_min, d2_roads = osrm_route(["akuigawa", "mima_udatsu", "oboke_boat", "iya_kazura", "michinoeki_oboke"])
    time.sleep(0.6)

    # Day 3: Michi-no-Eki Oboke -> Yakuoji -> Ohama Beach -> Hotel Shiroi Todai -> Michi-no-Eki Hiwasa
    d3_pts, d3_km, d3_min, d3_roads = osrm_route(["michinoeki_oboke", "yakuoji", "ohama_beach", "shiroi_todai", "michinoeki_hiwasa"])
    time.sleep(0.6)

    # Day 4: Michi-no-Eki Hiwasa -> Naruto Uzu-no-Michi -> Otsuka Museum -> Aratae-no-Yu Naruto
    d4_pts, d4_km, d4_min, d4_roads = osrm_route(["michinoeki_hiwasa", "uzunomichi", "otsuka_museum", "aratae_naruto"])
    time.sleep(0.6)

    # Day 5: Aratae-no-Yu Naruto -> Michi-no-Eki Awaji (via Onaruto Bridge) -> Dotonbori Osaka (via Akashi Kaikyo Bridge)
    d5_pts, d5_km, d5_min, d5_roads = osrm_route(["aratae_naruto", "michinoeki_awaji", "dotonbori"])
    time.sleep(0.6)

    # Day 6: Osaka City Tour (Dotonbori -> Osaka Castle -> Kuromon Market -> Dotonbori) - transit/walking, 0 campervan driving
    d6_pts, d6_km, _, d6_roads = osrm_route(["dotonbori", "osaka_castle", "kuromon", "dotonbori"])
    d6_min = 35.0  # City metro + walking transfer time between Osaka spots
    time.sleep(0.6)

    # Day 7: Nankai Namba -> Kansai International Airport (Rapi:t Airport Express rail)
    d7_pts, d7_km, d7_min = fetch_nankai_rapit_rail()

    # Apply realistic Japan driving time factor? Let's inspect raw OSRM durations!
    # OSRM uses realistic road speeds; let's check what OSRM returned and log everything clearly.
    segments = [
        {
            "id": "day1_drive1", "day": 1, "mode": "drive",
            "title_zh": "臨空城 → 和歌山港", "title_en": "Rinku Town → Wakayama Port",
            "distance_km": round(d1a_km, 1), "duration_min": round(d1a_min),
            "roads_sample": d1a_roads[:10],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in dp_simplify(d1a_pts, 0.00018)],
        },
        {
            "id": "day1_ferry", "day": 1, "mode": "ferry",
            "title_zh": "南海渡輪（和歌山港 → 德島港）", "title_en": "Nankai Ferry (Kii Channel)",
            "distance_km": round(d1f_km, 1), "duration_min": round(d1f_min),
            "roads_sample": ["南海フェリー (OSM way 42975873)"],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in d1f_pts],
        },
        {
            "id": "day1_drive2", "day": 1, "mode": "drive",
            "title_zh": "德島港 → 眉山 → 鮎喰川", "title_en": "Tokushima Port → Mt. Bizan → RV Park",
            "distance_km": round(d1b_km, 1), "duration_min": round(d1b_min),
            "roads_sample": d1b_roads[:10],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in dp_simplify(d1b_pts, 0.00012)],
        },
        {
            "id": "day2_drive", "day": 2, "mode": "drive",
            "title_zh": "德島市 → 美馬 → 大步危 → 祖谷溪", "title_en": "Tokushima → Mima → Oboke → Iya Valley",
            "distance_km": round(d2_km, 1), "duration_min": round(d2_min),
            "roads_sample": d2_roads[:12],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in dp_simplify(d2_pts, 0.00020)],
        },
        {
            "id": "day3_drive", "day": 3, "mode": "drive",
            "title_zh": "大步危 → 藥王寺 → 日和佐海岸", "title_en": "Oboke → Yakuoji → Hiwasa Coast",
            "distance_km": round(d3_km, 1), "duration_min": round(d3_min),
            "roads_sample": d3_roads[:12],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in dp_simplify(d3_pts, 0.00020)],
        },
        {
            "id": "day4_drive", "day": 4, "mode": "drive",
            "title_zh": "日和佐 → 鳴門渦之道 → 大塚美術館", "title_en": "Hiwasa → Naruto Whirlpools → Otsuka Museum",
            "distance_km": round(d4_km, 1), "duration_min": round(d4_min),
            "roads_sample": d4_roads[:12],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in dp_simplify(d4_pts, 0.00020)],
        },
        {
            "id": "day5_drive", "day": 5, "mode": "drive",
            "title_zh": "鳴門 → 大鳴門橋 → 淡路島 → 明石海峽大橋 → 大阪", "title_en": "Naruto → Awaji Island → Akashi Bridge → Osaka",
            "distance_km": round(d5_km, 1), "duration_min": round(d5_min),
            "roads_sample": d5_roads[:12],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in dp_simplify(d5_pts, 0.00020)],
        },
        {
            "id": "day6_city", "day": 6, "mode": "transit",
            "title_zh": "大阪市區全日遊（大阪城・黑門市場・道頓堀）", "title_en": "Osaka City (Castle · Kuromon · Dotonbori)",
            "distance_km": round(d6_km, 1), "duration_min": round(d6_min),
            "roads_sample": ["Osaka Metro & Walk"],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in dp_simplify(d6_pts, 0.00010)],
        },
        {
            "id": "day7_rail", "day": 7, "mode": "rail",
            "title_zh": "大阪難波 → 關西國際機場（南海機場快線）", "title_en": "Osaka Namba → Kansai Airport (Express Train)",
            "distance_km": round(d7_km, 1), "duration_min": round(d7_min),
            "roads_sample": ["南海特急ラピート (OSM rel 10386551)"],
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in d7_pts],
        },
    ]

    # Add cumulative km within each segment
    for seg in segments:
        cum = [0.0]
        for i in range(1, len(seg["pts"])):
            d = haversine_km(seg["pts"][i - 1][0], seg["pts"][i - 1][1], seg["pts"][i][0], seg["pts"][i][1])
            cum.append(round(cum[-1] + d, 3))
        seg["cum_km"] = cum

    # Day summaries
    days_summary = []
    for dnum in range(1, 8):
        dsegs = [s for s in segments if s["day"] == dnum]
        drive_km = round(sum(s["distance_km"] for s in dsegs if s["mode"] == "drive"), 1)
        ferry_km = round(sum(s["distance_km"] for s in dsegs if s["mode"] == "ferry"), 1)
        rail_km = round(sum(s["distance_km"] for s in dsegs if s["mode"] == "rail"), 1)
        transit_km = round(sum(s["distance_km"] for s in dsegs if s["mode"] == "transit"), 1)
        total_km = round(sum(s["distance_km"] for s in dsegs), 1)
        drive_min = sum(s["duration_min"] for s in dsegs if s["mode"] == "drive")
        ferry_min = sum(s["duration_min"] for s in dsegs if s["mode"] == "ferry")
        rail_min = sum(s["duration_min"] for s in dsegs if s["mode"] == "rail")
        transit_min = sum(s["duration_min"] for s in dsegs if s["mode"] == "transit")
        total_min = sum(s["duration_min"] for s in dsegs)
        days_summary.append({
            "day": dnum,
            "drive_km": drive_km,
            "ferry_km": ferry_km,
            "rail_km": rail_km,
            "transit_km": transit_km,
            "total_km": total_km,
            "drive_min": drive_min,
            "ferry_min": ferry_min,
            "rail_min": rail_min,
            "transit_min": transit_min,
            "total_min": total_min,
        })

    totals = {
        "total_distance_km": round(sum(d["total_km"] for d in days_summary), 1),
        "driving_distance_km": round(sum(d["drive_km"] for d in days_summary), 1),
        "ferry_distance_km": round(sum(d["ferry_km"] for d in days_summary), 1),
        "rail_distance_km": round(sum(d["rail_km"] for d in days_summary), 1),
        "city_transit_km": round(sum(d["transit_km"] for d in days_summary), 1),
        "driving_min": sum(d["drive_min"] for d in days_summary),
        "ferry_min": sum(d["ferry_min"] for d in days_summary),
        "rail_min": sum(d["rail_min"] for d in days_summary),
        "city_transit_min": sum(d["transit_min"] for d in days_summary),
        "travelling_min": sum(d["total_min"] for d in days_summary),
    }

    route_out = {
        "stops": {k: {"lat": v[0], "lon": v[1]} for k, v in STOPS.items()},
        "segments": segments,
        "days": days_summary,
        "totals": totals,
    }
    with open(os.path.join(DATA_DIR, "routes.json"), "w", encoding="utf-8") as f:
        json.dump(route_out, f, ensure_ascii=False)

    print("\n=== ROUTE SUMMARY ===")
    for d in days_summary:
        print(f"Day {d['day']}: total={d['total_km']:5.1f} km | drive={d['drive_km']:5.1f} km ({d['drive_min']}m) | ferry={d['ferry_km']:4.1f} km ({d['ferry_min']}m) | rail={d['rail_km']:4.1f} km ({d['rail_min']}m) | city={d['transit_km']:4.1f} km ({d['transit_min']}m)")
    print(f"TOTALS: {totals}")
    return route_out


# --- Coastline Stitching (Land on Left, CCW Bbox Closure) ---

def bbox_param(lon, lat, s, w, n, e):
    """Map a point on/outside bbox perimeter to a CCW parameter t in [0, 4).
    Edges CCW:
      0..1: bottom (south, w -> e)
      1..2: right  (east,  s -> n)
      2..3: top    (north, e -> w)
      3..4: left   (west,  n -> s)
    """
    # Clamp to nearest edge
    dists = [
        (abs(lat - s), 0, max(0.0, min(1.0, (lon - w) / (e - w)))),
        (abs(lon - e), 1, max(0.0, min(1.0, (lat - s) / (n - s)))),
        (abs(lat - n), 2, max(0.0, min(1.0, (e - lon) / (e - w)))),
        (abs(lon - w), 3, max(0.0, min(1.0, (n - lat) / (n - s)))),
    ]
    _, edge, frac = min(dists, key=lambda x: x[0])
    return edge + frac


def param_to_pt(t, s, w, n, e):
    t = t % 4.0
    if t < 1.0:
        return [w + t * (e - w), s]
    elif t < 2.0:
        return [e, s + (t - 1.0) * (n - s)]
    elif t < 3.0:
        return [e - (t - 2.0) * (e - w), n]
    else:
        return [w, n - (t - 3.0) * (n - s)]


def clip_chain_to_bbox(chain, s, w, n, e):
    """Keep points inside bbox; for open chains crossing bbox, find exact boundary entry/exit."""
    def inside(p):
        return w <= p[0] <= e and s <= p[1] <= n

    def intersect(p0, p1):
        # binary search boundary crossing
        lo, hi = 0.0, 1.0
        in0 = inside(p0)
        for _ in range(20):
            mid = 0.5 * (lo + hi)
            pm = [p0[0] + (p1[0] - p0[0]) * mid, p0[1] + (p1[1] - p0[1]) * mid]
            if inside(pm) == in0:
                lo = mid
            else:
                hi = mid
        t = 0.5 * (lo + hi)
        px = max(w, min(e, p0[0] + (p1[0] - p0[0]) * t))
        py = max(s, min(n, p0[1] + (p1[1] - p0[1]) * t))
        return [px, py]

    pieces = []
    cur = []
    for i, p in enumerate(chain):
        in_p = inside(p)
        if i == 0:
            if in_p:
                cur = [p]
        else:
            prev = chain[i - 1]
            in_prev = inside(prev)
            if in_prev and in_p:
                cur.append(p)
            elif in_prev and not in_p:
                cur.append(intersect(prev, p))
                pieces.append(cur)
                cur = []
            elif not in_prev and in_p:
                cur = [intersect(prev, p), p]
    if cur:
        pieces.append(cur)
    return pieces


def polygon_area_km2(poly):
    if len(poly) < 3:
        return 0.0
    lat_ref = sum(p[1] for p in poly) / len(poly)
    kx = 111.32 * math.cos(math.radians(lat_ref))
    ky = 110.574
    area = 0.0
    for i in range(len(poly)):
        x1, y1 = poly[i][0] * kx, poly[i][1] * ky
        x2, y2 = poly[(i + 1) % len(poly)][0] * kx, poly[(i + 1) % len(poly)][1] * ky
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def point_in_poly(lon, lat, poly):
    inside = False
    n = len(poly)
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > lat) != (yj > lat)) and (lon < (xj - xi) * (lat - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def point_in_land(lon, lat, polys):
    # Even-odd check across all polygons (or union: land polygons shouldn't overlap)
    c = 0
    for p in polys:
        if point_in_poly(lon, lat, p):
            c += 1
    return (c % 2) == 1


def fetch_coastlines():
    print("Fetching Overpass coastlines...")
    s, w, n, e = COAST_BBOX
    q = f"""[out:json][timeout:90];
    way["natural"="coastline"]({s},{w},{n},{e});
    out body;
    >;
    out skel qt;
    """
    data = overpass_query(q, timeout=120)
    nodes = {el["id"]: [el["lon"], el["lat"]] for el in data["elements"] if el["type"] == "node"}
    ways = [el["nodes"] for el in data["elements"] if el["type"] == "way" and len(el.get("nodes", [])) >= 2]
    print(f"  Coastline ways: {len(ways)}, nodes: {len(nodes)}")

    # Stitch directed chains (OSM coastline always has land on LEFT of way direction)
    by_start = {}
    for idx, wnodes in enumerate(ways):
        by_start.setdefault(wnodes[0], []).append(idx)

    used = [False] * len(ways)
    chains = []
    for i in range(len(ways)):
        if used[i]:
            continue
        used[i] = True
        chain = list(ways[i])
        # extend forward
        while True:
            end_n = chain[-1]
            if end_n == chain[0]:
                break
            cands = [j for j in by_start.get(end_n, []) if not used[j]]
            if not cands:
                break
            j = cands[0]
            used[j] = True
            chain.extend(ways[j][1:])
        chains.append(chain)

    # Second pass: stitch open chain tails to open chain heads
    merged = True
    while merged:
        merged = False
        head_map = {c[0]: idx for idx, c in enumerate(chains) if c[0] != c[-1]}
        for idx, c in enumerate(chains):
            if not c or c[0] == c[-1]:
                continue
            j = head_map.get(c[-1])
            if j is not None and j != idx and chains[j]:
                c.extend(chains[j][1:])
                chains[j] = []
                merged = True
                break
        chains = [c for c in chains if c]

    closed_polys = []
    open_chains_pts = []
    for c in chains:
        pts = [nodes[nid] for nid in c if nid in nodes]
        if len(pts) < 2:
            continue
        if c[0] == c[-1] and len(pts) >= 4:
            # Closed ring (island or closed coast)
            area = polygon_area_km2(pts)
            if area >= 0.08:  # filter tiny rocks for regional atlas clarity
                simp = dp_simplify(pts, 0.00055)
                if len(simp) >= 4:
                    closed_polys.append(simp)
        else:
            # Open chain — clip to COAST_BBOX
            pieces = clip_chain_to_bbox(pts, s, w, n, e)
            for pc in pieces:
                if len(pc) >= 2:
                    # Only treat as boundary-to-boundary open chain if endpoints are near bbox edge
                    open_chains_pts.append(dp_simplify(pc, 0.00055))

    # Close open coastline chains CCW along COAST_BBOX perimeter (land on left!)
    # Each open chain enters at t_start and exits at t_end.
    # Walking CCW from t_end to the NEXT chain's t_start encloses land on the left!
    print(f"  Closed islands: {len(closed_polys)}, open chains to close: {len(open_chains_pts)}")
    # Filter open chains whose endpoints actually lie on the bbox boundary
    boundary_chains = []
    for pc in open_chains_pts:
        def on_edge(p):
            return min(abs(p[0] - w), abs(p[0] - e), abs(p[1] - s), abs(p[1] - n)) < 0.02
        if on_edge(pc[0]) and on_edge(pc[-1]):
            t0 = bbox_param(pc[0][0], pc[0][1], s, w, n, e)
            t1 = bbox_param(pc[-1][0], pc[-1][1], s, w, n, e)
            boundary_chains.append({"pts": pc, "t_start": t0, "t_end": t1, "used": False})
        else:
            # tiny dangling piece inside bbox; ignore
            pass

    print(f"  Boundary-anchored open chains: {len(boundary_chains)}")
    # Walk CCW along perimeter to connect chain ends to next chain starts
    for bc in boundary_chains:
        if bc["used"]:
            continue
        poly = []
        cur = bc
        guard = 0
        while cur is not None and not cur["used"] and guard < 100:
            guard += 1
            cur["used"] = True
            poly.extend(cur["pts"])
            t_cur = cur["t_end"]
            # Find the chain (could be bc itself to close) with smallest positive CCW distance from t_cur to t_start
            best = None
            best_dt = 5.0
            for cand in boundary_chains:
                if cand["used"] and cand is not bc:
                    continue
                dt = (cand["t_start"] - t_cur) % 4.0
                if dt < 1e-9:
                    dt = 4.0
                if dt < best_dt:
                    best_dt = dt
                    best = cand
            if best is None:
                break
            # Add bbox corners crossed going CCW from t_cur to best["t_start"]
            t_target = t_cur + best_dt
            for corner in range(1, 9):
                if t_cur < corner < t_target:
                    poly.append(param_to_pt(corner % 4, s, w, n, e))
            if best is bc:
                break
            cur = best
        if len(poly) >= 4:
            area = polygon_area_km2(poly)
            if area >= 1.0:
                closed_polys.append(poly)

    # Mandatory Land/Water Verification (at least 3 land + 3 water points!)
    test_land = [
        ("Tokushima City",   134.5450, 34.0701),
        ("Oboke Gorge",      133.7600, 33.8810),
        ("Awaji Island (center)", 134.8500, 34.4000),
        ("Awaji Island (north)",  134.9800, 34.5600),
        ("Osaka City",       135.5015, 34.6690),
        ("Wakayama City",    135.1700, 34.2300),
        ("Hiwasa",           134.5300, 33.7300),
    ]
    test_water = [
        ("Kii Channel (Ferry mid)", 134.8600, 34.1300),
        ("Osaka Bay",               135.1800, 34.5500),
        ("Harima-nada Sea",         134.5500, 34.5200),
        ("Pacific Ocean (off Hiwasa)", 134.7000, 33.6000),
    ]
    print("\n=== MANDATORY LAND/WATER CHECK ===")
    ok = True
    for name, lon, lat in test_land:
        cnt = sum(1 for p in closed_polys if point_in_poly(lon, lat, p))
        res = (cnt % 2) == 1
        print(f"  LAND  {name:26s}: {'PASS' if res else 'FAIL'} (hits={cnt})")
        if not res:
            ok = False
    for name, lon, lat in test_water:
        cnt = sum(1 for p in closed_polys if point_in_poly(lon, lat, p))
        res = (cnt % 2) == 0
        print(f"  WATER {name:26s}: {'PASS' if res else 'FAIL'} (hits={cnt})")
        if not res:
            ok = False
    if not ok:
        raise RuntimeError("Land/Water polygon verification FAILED! Aborting.")

    # Round coordinates to 4 decimal places (~11m) to keep JSON light & fast
    land_out = [[[round(p[0], 4), round(p[1], 4)] for p in poly] for poly in closed_polys]
    return land_out


def fetch_context_roads_and_borders():
    print("Fetching Overpass major roads (motorway, trunk) & prefecture borders...")
    s, w, n, e = ROAD_BBOX
    q = f"""[out:json][timeout:90];
    (
      way["highway"~"^(motorway|trunk)$"]({s},{w},{n},{e});
    );
    out body;
    >;
    out skel qt;
    """
    data = overpass_query(q, timeout=120)
    nodes = {el["id"]: [el["lon"], el["lat"]] for el in data["elements"] if el["type"] == "node"}
    motorways = []
    trunks = []
    for el in data["elements"]:
        if el["type"] != "way":
            continue
        hw = el.get("tags", {}).get("highway", "")
        pts = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
        if len(pts) < 2:
            continue
        simp = dp_simplify(pts, 0.0009)
        rounded = [[round(p[0], 4), round(p[1], 4)] for p in simp]
        if hw == "motorway":
            motorways.append(rounded)
        elif hw == "trunk":
            trunks.append(rounded)
    print(f"  Context roads: motorways={len(motorways)}, trunks={len(trunks)}")
    return {"motorway": motorways, "trunk": trunks}


def main():
    routes_path = os.path.join(DATA_DIR, "routes.json")
    if os.path.exists(routes_path) and "--refresh-routes" not in sys.argv:
        print("Reusing cached routes.json (pass --refresh-routes to refetch)")
    else:
        build_routes()
    land = fetch_coastlines()
    roads = fetch_context_roads_and_borders()

    map_data = {
        "coast_bbox": COAST_BBOX,
        "land_polygons": land,
        "roads": roads,
    }
    with open(os.path.join(DATA_DIR, "map_data.json"), "w", encoding="utf-8") as f:
        json.dump(map_data, f, separators=(",", ":"))

    print(f"\nSaved routes.json & map_data.json to {DATA_DIR}")
    for fn in ("routes.json", "map_data.json"):
        sz = os.path.getsize(os.path.join(DATA_DIR, fn)) / 1024.0
        print(f"  {fn}: {sz:.1f} KB")


if __name__ == "__main__":
    main()
