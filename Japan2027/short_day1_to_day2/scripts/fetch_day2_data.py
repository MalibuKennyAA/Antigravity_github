#!/usr/bin/env python3
"""
Fetch rich OpenStreetMap coastlines, Yoshino/Iya/Akuigawa rivers, multi-tier
real roads (motorway, trunk, primary, secondary), and 4 individual OSRM vehicle
legs from Day 1 Residence (RV Park Akuigawa Oasis) to Day 2 Residence
(Michi-no-Eki Oboke Lapis Oboke).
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
    "User-Agent": "Japan2027Day1ToDay2Short/1.0 (antigravity-local)",
    "Accept": "application/json",
}

OVERPASS_URLS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]

# Verified OSM coordinates (lat, lon)
STOPS = {
    "day1_rv":          (34.063691, 134.495115),  # RV Park Akuigawa Oasis (名東町2丁目)
    "mima_udatsu":      (34.067219, 134.146751),  # 美馬市 卯建房屋街道 (道の駅 藍ランドうだつ)
    "oboke_boat":       (33.883966, 133.759576),  # 大步危峽谷遊覽船 (大歩危峡まんなか)
    "iya_kazura":       (33.875094, 133.835422),  # 祖谷蔓橋 (祖谷のかずら橋)
    "day2_rv":          (33.881078, 133.760096),  # 道之驛 大步危 Lapis Oboke (道の駅大歩危)
}

# Generous bounding box for coastline stitching (south, west, north, east)
COAST_BBOX = (33.40, 133.30, 34.55, 135.10)
DETAIL_BBOX = (33.72, 133.58, 34.25, 134.72)


def haversine_km(lon1, lat1, lon2, lat2):
    R = 6371.0088
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(min(1.0, math.sqrt(a)))


def dp_simplify(pts, eps):
    if len(pts) <= 2:
        return pts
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
                d2 = (px - (x0 + t * dx)) ** 2 + (py - (y0 + t * dy)) ** 2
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


def osrm_leg(k_from, k_to):
    c0 = f"{STOPS[k_from][1]:.6f},{STOPS[k_from][0]:.6f}"
    c1 = f"{STOPS[k_to][1]:.6f},{STOPS[k_to][0]:.6f}"
    url = f"https://router.project-osrm.org/route/v1/driving/{c0};{c1}?overview=full&geometries=geojson&steps=true"
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers=HEADERS)
            with urllib.request.urlopen(req, timeout=30) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            if data.get("code") != "Ok":
                raise RuntimeError(f"OSRM error: {data}")
            route = data["routes"][0]
            pts = route["geometry"]["coordinates"]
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
    raise RuntimeError(f"OSRM failed for {k_from} -> {k_to}")


def build_legs():
    print("Fetching 4 individual OSRM vehicle legs (Day 1 RV -> Day 2 RV)...")
    leg_defs = [
        ("leg1", "day1_rv",     "mima_udatsu", "RV Park 鮎喰川綠洲 → 美馬 卯建房屋街道", "RV Park Akuigawa → Mima Udatsu Street"),
        ("leg2", "mima_udatsu", "oboke_boat",  "美馬 卯建房屋街道 → 大步危峽谷遊覽船", "Mima Udatsu Street → Oboke Gorge Boat"),
        ("leg3", "oboke_boat",  "iya_kazura",  "大步危峽谷遊覽船 → 祖谷蔓橋",         "Oboke Gorge Boat → Iya Kazurabashi"),
        ("leg4", "iya_kazura",  "day2_rv",     "祖谷蔓橋 → 道之驛 大步危 Lapis Oboke", "Iya Kazurabashi → Michi-no-Eki Oboke"),
    ]
    legs = []
    for lid, kf, kt, t_zh, t_en in leg_defs:
        pts, dist_km, dur_min, roads = osrm_leg(kf, kt)
        simp = dp_simplify(pts, 0.00009)  # high precision for mountain bends!
        cum = [0.0]
        for i in range(1, len(simp)):
            cum.append(round(cum[-1] + haversine_km(simp[i-1][0], simp[i-1][1], simp[i][0], simp[i][1]), 3))
        leg_obj = {
            "id": lid,
            "from": kf,
            "to": kt,
            "title_zh": t_zh,
            "title_en": t_en,
            "distance_km": round(dist_km, 1),
            "duration_min": round(dur_min),
            "roads": roads,
            "pts": [[round(p[0], 5), round(p[1], 5)] for p in simp],
            "cum_km": cum,
        }
        legs.append(leg_obj)
        print(f"  {lid}: {dist_km:5.1f} km | {round(dur_min):3d}m | pts={len(simp):4d} | roads={roads[:8]}")
        time.sleep(0.5)

    totals = {
        "total_distance_km": round(sum(l["distance_km"] for l in legs), 1),
        "total_driving_min": sum(l["duration_min"] for l in legs),
        "legs_count": len(legs),
    }
    out = {
        "stops": {k: {"lat": v[0], "lon": v[1]} for k, v in STOPS.items()},
        "legs": legs,
        "totals": totals,
    }
    with open(os.path.join(DATA_DIR, "routes.json"), "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False)
    print(f"TOTAL DAY 1 RV -> DAY 2 RV: {totals['total_distance_km']} km, {totals['total_driving_min']} min")
    return out


# --- Coastline Stitching ---
def bbox_param(lon, lat, s, w, n, e):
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
    if t < 1.0:   return [w + t * (e - w), s]
    elif t < 2.0: return [e, s + (t - 1.0) * (n - s)]
    elif t < 3.0: return [e - (t - 2.0) * (e - w), n]
    else:         return [w, n - (t - 3.0) * (n - s)]


def clip_chain_to_bbox(chain, s, w, n, e):
    def inside(p):
        return w <= p[0] <= e and s <= p[1] <= n
    def intersect(p0, p1):
        lo, hi = 0.0, 1.0
        in0 = inside(p0)
        for _ in range(20):
            mid = 0.5 * (lo + hi)
            pm = [p0[0] + (p1[0] - p0[0]) * mid, p0[1] + (p1[1] - p0[1]) * mid]
            if inside(pm) == in0: lo = mid
            else: hi = mid
        t = 0.5 * (lo + hi)
        return [max(w, min(e, p0[0] + (p1[0] - p0[0]) * t)), max(s, min(n, p0[1] + (p1[1] - p0[1]) * t))]
    pieces, cur = [], []
    for i, p in enumerate(chain):
        in_p = inside(p)
        if i == 0:
            if in_p: cur = [p]
        else:
            prev = chain[i - 1]
            in_prev = inside(prev)
            if in_prev and in_p: cur.append(p)
            elif in_prev and not in_p:
                cur.append(intersect(prev, p))
                pieces.append(cur)
                cur = []
            elif not in_prev and in_p:
                cur = [intersect(prev, p), p]
    if cur: pieces.append(cur)
    return pieces


def polygon_area_km2(poly):
    if len(poly) < 3: return 0.0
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


def fetch_coastlines():
    print("Fetching Overpass coastlines...")
    s, w, n, e = COAST_BBOX
    q = f"""[out:json][timeout:90];
    way["natural"="coastline"]({s},{w},{n},{e});
    out body; >; out skel qt;"""
    data = overpass_query(q, timeout=120)
    nodes = {el["id"]: [el["lon"], el["lat"]] for el in data["elements"] if el["type"] == "node"}
    ways = [el["nodes"] for el in data["elements"] if el["type"] == "way" and len(el.get("nodes", [])) >= 2]

    by_start = {}
    for idx, wn in enumerate(ways):
        by_start.setdefault(wn[0], []).append(idx)
    used = [False] * len(ways)
    chains = []
    for i in range(len(ways)):
        if used[i]: continue
        used[i] = True
        c = list(ways[i])
        while c[-1] != c[0]:
            cands = [j for j in by_start.get(c[-1], []) if not used[j]]
            if not cands: break
            j = cands[0]
            used[j] = True
            c.extend(ways[j][1:])
        chains.append(c)

    merged = True
    while merged:
        merged = False
        hmap = {c[0]: idx for idx, c in enumerate(chains) if c[0] != c[-1]}
        for idx, c in enumerate(chains):
            if not c or c[0] == c[-1]: continue
            j = hmap.get(c[-1])
            if j is not None and j != idx and chains[j]:
                c.extend(chains[j][1:])
                chains[j] = []
                merged = True
                break
        chains = [c for c in chains if c]

    closed_polys = []
    open_chains = []
    for c in chains:
        pts = [nodes[nid] for nid in c if nid in nodes]
        if len(pts) < 2: continue
        if c[0] == c[-1] and len(pts) >= 4:
            if polygon_area_km2(pts) >= 0.05:
                simp = dp_simplify(pts, 0.00035)
                if len(simp) >= 4: closed_polys.append(simp)
        else:
            for pc in clip_chain_to_bbox(pts, s, w, n, e):
                if len(pc) >= 2: open_chains.append(dp_simplify(pc, 0.00035))

    boundary_chains = []
    for pc in open_chains:
        def on_edge(p):
            return min(abs(p[0]-w), abs(p[0]-e), abs(p[1]-s), abs(p[1]-n)) < 0.02
        if on_edge(pc[0]) and on_edge(pc[-1]):
            boundary_chains.append({
                "pts": pc,
                "t_start": bbox_param(pc[0][0], pc[0][1], s, w, n, e),
                "t_end": bbox_param(pc[-1][0], pc[-1][1], s, w, n, e),
                "used": False,
            })

    for bc in boundary_chains:
        if bc["used"]: continue
        poly, cur, guard = [], bc, 0
        while cur is not None and not cur["used"] and guard < 100:
            guard += 1
            cur["used"] = True
            poly.extend(cur["pts"])
            t_cur = cur["t_end"]
            best, best_dt = None, 5.0
            for cand in boundary_chains:
                if cand["used"] and cand is not bc: continue
                dt = (cand["t_start"] - t_cur) % 4.0
                if dt < 1e-9: dt = 4.0
                if dt < best_dt:
                    best_dt, best = dt, cand
            if best is None: break
            t_target = t_cur + best_dt
            for corner in range(1, 9):
                if t_cur < corner < t_target:
                    poly.append(param_to_pt(corner % 4, s, w, n, e))
            if best is bc: break
            cur = best
        if len(poly) >= 4 and polygon_area_km2(poly) >= 1.0:
            closed_polys.append(poly)

    # Mandatory Land/Water check
    test_land = [
        ("RV Park Akuigawa", 134.4951, 34.0637),
        ("Mima Udatsu",      134.1468, 34.0672),
        ("Oboke Gorge",      133.7596, 33.8840),
        ("Iya Kazurabashi",  133.8354, 33.8751),
    ]
    test_water = [
        ("Kii Channel",      134.8200, 34.0500),
        ("Harima-nada",      134.4500, 34.4500),
        ("Off Naruto East",  134.7500, 34.2500),
    ]
    print("=== MANDATORY LAND/WATER CHECK ===")
    ok = True
    for nm, lon, lat in test_land:
        hits = sum(1 for p in closed_polys if point_in_poly(lon, lat, p))
        res = (hits % 2) == 1
        print(f"  LAND  {nm:20s}: {'PASS' if res else 'FAIL'} (hits={hits})")
        if not res: ok = False
    for nm, lon, lat in test_water:
        hits = sum(1 for p in closed_polys if point_in_poly(lon, lat, p))
        res = (hits % 2) == 0
        print(f"  WATER {nm:20s}: {'PASS' if res else 'FAIL'} (hits={hits})")
        if not res: ok = False
    if not ok:
        raise RuntimeError("Land/Water verification FAILED!")

    return [[[round(p[0], 4), round(p[1], 4)] for p in poly] for poly in closed_polys]


def fetch_rivers_and_roads():
    overview_map = os.path.join(os.path.dirname(BASE_DIR), "short_tokushima_2027", "data", "map_data.json")
    s, w, n, e = DETAIL_BBOX
    motorways, trunks = [], []
    if os.path.exists(overview_map):
        with open(overview_map, "r", encoding="utf-8") as f:
            ov = json.load(f)
        def in_box(line):
            return any(w <= p[0] <= e and s <= p[1] <= n for p in line)
        motorways = [l for l in ov["roads"]["motorway"] if in_box(l)]
        trunks = [l for l in ov["roads"]["trunk"] if in_box(l)]
        print(f"  Reused cached corridor roads: motorway={len(motorways)}, trunk={len(trunks)}")

    rivers = []
    try:
        print("Fetching Tokushima rivers (Yoshino, Iya, Akuigawa)...")
        q_riv = f'[out:json][timeout:45]; way["waterway"="river"](33.76,133.65,34.18,134.62); out body; >; out skel qt;'
        data = overpass_query(q_riv, timeout=55)
        nodes = {el["id"]: [el["lon"], el["lat"]] for el in data["elements"] if el["type"] == "node"}
        for el in data["elements"]:
            if el["type"] != "way": continue
            pts = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
            if len(pts) >= 2:
                rivers.append([[round(p[0], 4), round(p[1], 4)] for p in dp_simplify(pts, 0.00035)])
        print(f"  Rivers={len(rivers)}")
    except Exception as exc:
        print(f"  Warning: rivers query skipped ({exc})", file=sys.stderr)

    primaries, secondaries = [], []
    try:
        print("Fetching corridor primary & secondary roads...")
        q_rd = f'[out:json][timeout:45]; way["highway"~"^(primary|secondary)$"](33.80,133.68,34.14,134.58); out body; >; out skel qt;'
        data = overpass_query(q_rd, timeout=55)
        nodes = {el["id"]: [el["lon"], el["lat"]] for el in data["elements"] if el["type"] == "node"}
        for el in data["elements"]:
            if el["type"] != "way": continue
            hw = el.get("tags", {}).get("highway", "")
            pts = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
            if len(pts) < 2: continue
            r = [[round(p[0], 4), round(p[1], 4)] for p in dp_simplify(pts, 0.00045)]
            if hw == "primary": primaries.append(r)
            elif hw == "secondary": secondaries.append(r)
        print(f"  Primary={len(primaries)}, Secondary={len(secondaries)}")
    except Exception as exc:
        print(f"  Warning: primary/secondary query skipped ({exc})", file=sys.stderr)

    return {
        "rivers": rivers,
        "roads": {
            "motorway": motorways,
            "trunk": trunks,
            "primary": primaries,
            "secondary": secondaries,
        },
    }


def main():
    # Reuse verified full Shikoku/Awaji coastline polygons from overview dataset if present
    overview_map = os.path.join(os.path.dirname(BASE_DIR), "short_tokushima_2027", "data", "map_data.json")
    if os.path.exists(overview_map):
        print("Loading verified coastline polygons from overview map_data.json...")
        with open(overview_map, "r", encoding="utf-8") as f:
            closed_polys = json.load(f)["land_polygons"]
    else:
        closed_polys = fetch_coastlines()

    # Mandatory Land/Water check (4 land + 3 true water points)
    test_land = [
        ("RV Park Akuigawa", 134.4951, 34.0637),
        ("Mima Udatsu",      134.1468, 34.0672),
        ("Oboke Gorge",      133.7596, 33.8840),
        ("Iya Kazurabashi",  133.8354, 33.8751),
    ]
    test_water = [
        ("Kii Channel (mid)",   134.8200, 34.0500),
        ("Harima-nada Sea",     134.4500, 34.4500),
        ("Kii Channel (south)", 134.7800, 33.9000),
    ]
    print("=== MANDATORY LAND/WATER CHECK ===")
    ok = True
    for nm, lon, lat in test_land:
        hits = sum(1 for p in closed_polys if point_in_poly(lon, lat, p))
        res = (hits % 2) == 1
        print(f"  LAND  {nm:20s}: {'PASS' if res else 'FAIL'} (hits={hits})")
        if not res: ok = False
    for nm, lon, lat in test_water:
        hits = sum(1 for p in closed_polys if point_in_poly(lon, lat, p))
        res = (hits % 2) == 0
        print(f"  WATER {nm:20s}: {'PASS' if res else 'FAIL'} (hits={hits})")
        if not res: ok = False
    if not ok:
        raise RuntimeError("Land/Water verification FAILED!")

    rr = fetch_rivers_and_roads()
    map_data = {
        "coast_bbox": COAST_BBOX,
        "detail_bbox": DETAIL_BBOX,
        "land_polygons": closed_polys,
        "rivers": rr["rivers"],
        "roads": rr["roads"],
    }
    with open(os.path.join(DATA_DIR, "map_data.json"), "w", encoding="utf-8") as f:
        json.dump(map_data, f, separators=(",", ":"))
    for fn in ("routes.json", "map_data.json"):
        print(f"  Saved {fn}: {os.path.getsize(os.path.join(DATA_DIR, fn))/1024:.1f} KB")


if __name__ == "__main__":
    if not os.path.exists(os.path.join(DATA_DIR, "routes.json")) or "--refresh-routes" in sys.argv:
        build_legs()
    else:
        print("Reusing cached routes.json")
    main()
