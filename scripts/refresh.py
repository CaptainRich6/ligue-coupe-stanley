#!/usr/bin/env python3
"""Daily refresh for Ligue de COUPE STANLEY.

Reads the private ESPN league (needs the espn_s2 and SWID cookies, supplied only through
environment variables), the public NHL standings, and ESPN's public injury list, then writes
docs/data.json for the web page.  Nothing secret is ever printed or written to a file.
"""
import os, sys, re, json, math, copy, time, unicodedata, datetime as dt
from collections import defaultdict
from pathlib import Path
from zoneinfo import ZoneInfo
import requests

ROOT = Path(os.environ.get("REFRESH_ROOT") or Path(__file__).resolve().parent.parent)
DATA_PATH = ROOT / "docs" / "data.json"
RANKS_PATH = ROOT / "rankings.txt"
LEAGUE, SEASON = 1933997545, 2027
BASE = f"https://lm-api-reads.fantasy.espn.com/apis/v3/games/fhl/seasons/{SEASON}/segments/0/leagues/{LEAGUE}"
INJ_URL = "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/injuries"
NHL_URL = "https://api-web.nhle.com/v1/standings/now"
DEBUG = os.environ.get("DEBUG", "0").lower() in ("1", "true", "yes")
TZ = ZoneInfo("America/Toronto")
NHL_FIX = {"NJD": "NJ", "TBL": "TB", "SJS": "SJ", "LAK": "LA"}
ALIASES = {"arseniy gritsyuk": "arseny gritsyuk"}
INJ_TAG = {"DAY_TO_DAY": "DTD", "OUT": "O", "INJURY_RESERVE": "IR", "SUSPENSION": "O"}
INJ_DEFAULT_DAYS = {"IR": 14, "O": 7, "DTD": 2}
LAST30_SPLIT = 3          # ESPN statSplitTypeId for "Last 30"
SEASON_START = dt.date(2026, 10, 7)
SK = ["gp", "g", "a", "ppp", "shp", "sog", "hit", "blk"]
GK = ["gp", "w", "ga", "sv", "so", "otl"]
PRIVATE = {"members", "owners", "primaryOwner", "displayName", "firstName", "lastName", "logo", "notificationSettings", "email", "id_member"}


def log(*a):
    print(*a, flush=True)


def norm(s):
    s = unicodedata.normalize("NFKD", s or "")
    s = "".join(c for c in s if not unicodedata.combining(c)).lower().replace("-", " ")
    s = re.sub(r"[^a-z0-9 ]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return ALIASES.get(s, s)


def scrub(o, depth=0):
    """Copy of o with personal fields removed, for safe printing in a public log."""
    if isinstance(o, dict):
        return {k: scrub(v, depth + 1) for k, v in o.items() if k not in PRIVATE}
    if isinstance(o, list):
        return [scrub(v, depth + 1) for v in o[:3]]
    return o


def shape(o, depth=0, maxd=3):
    if depth >= maxd:
        return "…"
    if isinstance(o, dict):
        return {k: shape(v, depth + 1, maxd) for k, v in list(o.items())[:25] if k not in PRIVATE}
    if isinstance(o, list):
        return [shape(o[0], depth + 1, maxd), f"(+{len(o)-1} more)"] if o else []
    return type(o).__name__ if not isinstance(o, (int, float, str)) else (o if isinstance(o, (int, float)) or len(o) < 40 else o[:40])


def http_get(url, cookies=None, params=None, headers=None, tries=3):
    last = None
    for i in range(tries):
        try:
            r = requests.get(url, params=params, headers=headers, cookies=cookies, timeout=60)
            if r.status_code in (401, 403):
                raise SystemExit(f"ESPN refused the request (HTTP {r.status_code}). The espn_s2 and SWID cookies are missing or expired: copy fresh ones into the GitHub secrets.")
            r.raise_for_status()
            j = r.json()
            if isinstance(j, dict) and "not authorized" in json.dumps(j.get("messages", "")).lower():
                raise SystemExit("ESPN says this account is not authorized to view the league. Check that the espn_s2 and SWID secrets are set and current.")
            return j
        except requests.RequestException as e:
            last = e
            time.sleep(2 * (i + 1))
        except ValueError as e:
            last = e
            time.sleep(2)
    raise SystemExit(f"Request failed after {tries} tries: {url.split('?')[0]} ({last})")


# ---------------------------------------------------------------- ESPN
def fetch_league(cookies):
    params = [("view", v) for v in ("mTeam", "mRoster", "mSettings", "mMatchup", "mStandings")]
    return http_get(BASE, cookies, params)


def fetch_players(cookies):
    out, offset, page = [], 0, 250
    while offset < 2500:
        filt = {"players": {"filterStatus": {"value": ["FREEAGENT", "WAIVERS", "ONTEAM"]}, "limit": page, "offset": offset,
                            "sortPercOwned": {"sortPriority": 1, "sortAsc": False},
                            "sortDraftRanks": {"sortPriority": 100, "sortAsc": True, "value": "STANDARD"}}}
        j = http_get(BASE, cookies, [("view", "kona_player_info")], {"x-fantasy-filter": json.dumps(filt)})
        arr = j.get("players", []) if isinstance(j, dict) else []
        out += arr
        if len(arr) < page:
            break
        offset += page
    return out


def season_stats(pl):
    """(raw stats dict, applied total) for the full-season actual split."""
    for st in (pl.get("player") or {}).get("stats", []) or []:
        if st.get("seasonId") == SEASON and st.get("statSourceId") == 0 and st.get("statSplitTypeId") == 0:
            return {str(k): v for k, v in (st.get("stats") or {}).items()}, st.get("appliedTotal")
    return {}, None


def split_stats(pl, split):
    """(raw stats dict, applied total) for another split of the season: 1 = last 7 days, 2 = last 15, 3 = last 30."""
    for st in (pl.get("player") or {}).get("stats", []) or []:
        if st.get("seasonId") == SEASON and st.get("statSourceId") == 0 and st.get("statSplitTypeId") == split:
            return {str(k): v for k, v in (st.get("stats") or {}).items()}, st.get("appliedTotal")
    return {}, None


def calc_points(v, pos):
    if pos == "G":
        return 4 * v.get("w", 0) + v.get("otl", 0) + 3 * v.get("so", 0) + 0.2 * v.get("sv", 0) - 2 * v.get("ga", 0)
    return 2 * v.get("g", 0) + v.get("a", 0) + .5 * v.get("ppp", 0) + .5 * v.get("shp", 0) + .1 * v.get("sog", 0) + .1 * v.get("hit", 0) + .5 * v.get("blk", 0)


def pearson(xs, ys):
    n = len(xs)
    if n < 3:
        return 0.0
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs); syy = sum((y - my) ** 2 for y in ys)
    if sxx == 0 or syy == 0:
        return 0.0
    return sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / math.sqrt(sxx * syy)


def calibrate(rows, anchors, cats, min_corr=0.95):
    """Work out which ESPN stat id means which category by correlating with yesterday's known values."""
    ids = set()
    for _, s in rows:
        ids |= set(s)
    scores = {}
    for cat in cats:
        pairs = [(anchors[nm][cat], s) for nm, s in rows if nm in anchors and anchors[nm].get(cat) is not None]
        if len(pairs) < 25:
            continue
        for i in ids:
            xs = [float(a) for a, _ in pairs]; ys = [float(s.get(i) or 0) for _, s in pairs]
            scores[(cat, i)] = pearson(xs, ys)
    mapping, used = {}, set()
    for (cat, i), c in sorted(scores.items(), key=lambda kv: -kv[1]):
        if cat in mapping or i in used or c < min_corr:
            continue
        mapping[cat] = i; used.add(i)
    return mapping, scores


def vote(pairs):
    v = defaultdict(lambda: defaultdict(int))
    for k, val in pairs:
        if k is not None and val:
            v[k][val] += 1
    return {k: max(d, key=d.get) for k, d in v.items()}


# ---------------------------------------------------------------- NHL / injuries / rankings
def fetch_nhl_games(date=None):
    j = http_get(NHL_URL if not date else f"https://api-web.nhle.com/v1/standings/{date}")
    out = {}
    for t in j.get("standings", []):
        ab = (t.get("teamAbbrev") or {}).get("default") or ""
        out[NHL_FIX.get(ab, ab)] = int(t.get("gamesPlayed", 0))
    return out


def fetch_espn_injuries():
    try:
        j = http_get(INJ_URL)
    except SystemExit as e:
        log("warning: ESPN injury feed unavailable:", e)
        return {}
    found = {}

    def walk(o):
        if isinstance(o, dict):
            ath = o.get("athlete")
            if isinstance(ath, dict):
                name = ath.get("displayName") or ath.get("fullName")
                det = o.get("details") or {}
                rd = det.get("returnDate") or o.get("returnDate")
                if name:
                    found[norm(name)] = {"date": (rd or "")[:10] or None, "status": o.get("status"), "type": det.get("type")}
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)
    walk(j)
    return found


RANK_RE = re.compile(r"(\d{1,3})\.\s*([A-Za-z\u00C0-\u017F'’.\- ]+?),\s*[A-Za-z\u00C0-\u017F.'’ \-]+?,\s*([A-Z]{1,3}\d{1,3})")


def read_rankings():
    if not RANKS_PATH.exists():
        return {}, None
    text = RANKS_PATH.read_text(encoding="utf-8")
    label = None
    m = re.search(r"^#\s*date:\s*(.+)$", text, re.M | re.I)
    if m:
        label = m.group(1).strip()
    ranks = {}
    for r, name, code in RANK_RE.findall(text):
        ranks[norm(name)] = int(r)
    return ranks, label


# ---------------------------------------------------------------- build
def build(cookies=None, league=None, espn_players=None, nhl_games=None, injuries=None, nhl_games30=None):
    prev = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    now = dt.datetime.now(TZ)
    league = league if league is not None else fetch_league(cookies)
    espn_players = espn_players if espn_players is not None else fetch_players(cookies)
    nhl_games = nhl_games if nhl_games is not None else fetch_nhl_games()
    injuries = injuries if injuries is not None else fetch_espn_injuries()
    if DEBUG:
        log("league keys:", list(league.keys()))
        log("league shape:", json.dumps(shape(league), default=str)[:1800])
        log("first player entry shape:", json.dumps(shape(espn_players[0] if espn_players else {}, 0, 4), default=str)[:1800])
        log("players returned:", len(espn_players))

    codes = prev["codes"]                       # team name -> code
    teams = {t["id"]: t for t in league.get("teams", [])}
    id2code = {tid: t.get("abbrev") for tid, t in teams.items()}
    if len(teams) != 12:
        raise SystemExit(f"Expected 12 teams, found {len(teams)}.")
    if set(id2code.values()) != set(codes.values()):
        log("warning: team abbreviations differ from stored codes:", sorted(set(id2code.values()) ^ set(codes.values())))

    # yesterday's data are the anchors for decoding ESPN's stat ids, team ids and position ids
    anchors, a_team, a_pos, a_name = {}, {}, {}, {}
    for p in prev["players"]:
        if p.get("nodata"):
            continue
        k = norm(p["n"]); a_name[k] = p["n"]; a_team[k] = p.get("nhl"); a_pos[k] = p.get("pos")
        if p.get("gp", 0) > 0:
            anchors[k] = {c: p.get(c) for c in (GK if p["pos"] == "G" else SK)}

    entries = []
    for e in espn_players:
        pl = e.get("player") or {}
        nm = pl.get("fullName")
        if not nm:
            continue
        stats, applied = season_stats(e)
        entries.append({"e": e, "pl": pl, "name": nm, "k": norm(nm), "stats": stats, "applied": applied, "l30": split_stats(e, LAST30_SPLIT)})
    log(f"ESPN returned {len(entries)} players")

    pos_map = vote([(x["pl"].get("defaultPositionId"), a_pos.get(x["k"])) for x in entries])
    team_map = vote([(x["pl"].get("proTeamId"), a_team.get(x["k"])) for x in entries])
    pos_map.setdefault(5, "G"); pos_map.setdefault(4, "D")
    for pid in (1, 2, 3):
        pos_map.setdefault(pid, "F")
    sk_rows = [(x["k"], x["stats"]) for x in entries if pos_map.get(x["pl"].get("defaultPositionId")) != "G" and x["stats"]]
    gk_rows = [(x["k"], x["stats"]) for x in entries if pos_map.get(x["pl"].get("defaultPositionId")) == "G" and x["stats"]]
    sk_anch = {k: v for k, v in anchors.items() if a_pos.get(k) != "G"}
    gk_anch = {k: v for k, v in anchors.items() if a_pos.get(k) == "G"}
    sk_map, sk_sc = calibrate(sk_rows, sk_anch, SK)
    gk_map, gk_sc = calibrate(gk_rows, gk_anch, GK)
    log("skater stat ids:", sk_map, "| goalie stat ids:", gk_map)
    if DEBUG:
        for cat in SK:
            top = sorted([(round(c, 3), i) for (cc, i), c in sk_sc.items() if cc == cat], reverse=True)[:3]
            log(f"  skater {cat}: best candidates {top}")
        for cat in GK:
            top = sorted([(round(c, 3), i) for (cc, i), c in gk_sc.items() if cc == cat], reverse=True)[:3]
            log(f"  goalie {cat}: best candidates {top}")
    if "gp" not in sk_map or "gp" not in gk_map:
        raise SystemExit("Could not identify the games-played stat in ESPN's data. Run the workflow manually with debug on and send the log to Claude.")

    seen_splits = defaultdict(int)
    for x in entries[:200]:
        for st in (x["pl"].get("stats") or []):
            if st.get("seasonId") == SEASON and st.get("statSourceId") == 0:
                seen_splits[st.get("statSplitTypeId")] += 1
    log("stat splits ESPN returned (split id: players among the first 200):", dict(seen_splits))
    ranks, rank_label = read_rankings()
    if not ranks:
        ranks = {norm(p["n"]): p["r11"] for p in prev["players"] if p.get("r11")}
        rank_label = prev.get("rankDate")
    tg = {k: v for k, v in nhl_games.items() if v}
    if len(tg) < 30:
        raise SystemExit(f"NHL standings returned only {len(tg)} teams.")

    players, own_now, mism, n_l30, bad_l30 = [], {}, 0, 0, 0
    for x in entries:
        pl, e = x["pl"], x["e"]
        pos = pos_map.get(pl.get("defaultPositionId"), "F")
        gmap = gk_map if pos == "G" else sk_map
        cats = GK if pos == "G" else SK
        vals = {c: float(x["stats"].get(gmap[c], 0) or 0) if c in gmap else 0.0 for c in cats}
        gp = int(vals["gp"])
        nhl = team_map.get(pl.get("proTeamId")) or a_team.get(x["k"]) or ""
        status = e.get("status")
        own = "WA" if status == "WAIVERS" else "FA" if status == "FREEAGENT" else id2code.get(e.get("onTeamId"), "FA")
        tag = INJ_TAG.get(pl.get("injuryStatus"), "")
        name = a_name.get(x["k"], x["name"])
        rec = {"n": name, "nhl": nhl, "pos": pos, "own": own, "tag": tag, "gp": gp}
        for c in cats[1:]:
            if gp > 0:
                rec[c] = int(vals[c])
        calc = calc_points(vals, pos)
        applied = x["applied"]
        if gp > 0 and applied is not None and abs(calc - applied) > 0.1:
            mism += 1
            if mism <= 5:
                log(f"  points check: {name} recomputed {calc:.1f} vs ESPN {applied}")
        rec["pts"] = round(float(applied) if (gp > 0 and applied is not None) else (calc if gp > 0 else 0.0), 1)
        s30, a30 = x["l30"]
        if s30 and gp > 0:
            v30 = {c: float(s30.get(gmap[c], 0) or 0) if c in gmap else 0.0 for c in cats}
            gp30 = int(v30["gp"])
            if 0 < gp30 <= gp:
                rec["l30"] = dict({"gp": gp30}, **{c: int(v30[c]) for c in cats[1:]}, pts=round(float(a30) if a30 is not None else calc_points(v30, pos), 1))
                n_l30 += 1
            elif gp30 > gp:
                bad_l30 += 1
        rec["T"] = tg.get(nhl, 0)
        rec["r11"] = ranks.get(x["k"])
        rec["r30"] = None
        if gp > 0 or own not in ("FA", "WA") or rec["r11"]:
            players.append(rec); own_now[name] = own
    if sum(1 for p in players if p["gp"] > 0) < 300:
        raise SystemExit("Fewer than 300 players with games played: ESPN's response did not look right, so the data file was left unchanged.")
    log(f"{len(players)} players kept; {mism} point totals differ from ESPN's by more than 0.1")
    log(f"last-30 split found for {n_l30} players" + (f" ({bad_l30} ignored because the 30-day games exceeded the season total)" if bad_l30 else ""))
    if n_l30 < 100:
        log("warning: ESPN did not return a usable Last-30 split, so momentum tags will not appear. Run with debug on and send the log to Claude.")
    unmatched_t = sorted({p["n"] for p in players if p["gp"] > 0 and not p["T"]})
    if unmatched_t:
        log("warning: no NHL team games for:", unmatched_t[:10])

    # NHL games played 30 days ago (for the rank as it stood then)
    d30 = (now - dt.timedelta(days=30)).strftime("%Y-%m-%d")
    tg30 = nhl_games30
    if tg30 is None:
        try:
            tg30 = {k: v for k, v in fetch_nhl_games(d30).items() if v}
        except SystemExit as ex:
            log("warning: could not read NHL standings for", d30, "-", ex); tg30 = {}
    if len(tg30) < 30:
        elapsed = max(1, (now.date() - SEASON_START).days)
        tg30 = {k: max(0, v - round(v * 30 / elapsed)) for k, v in tg.items()}
        log("games played 30 days ago estimated from the season pace (NHL standings for that date were unavailable)")

    # standings, schedule, settings
    stand, ok_stand = {}, True
    for t in teams.values():
        o = (t.get("record") or {}).get("overall") or {}
        stand[t["abbrev"]] = [int(o.get("wins", 0)), int(o.get("losses", 0)), round(o.get("pointsFor", 0), 1), round(o.get("pointsAgainst", 0), 1), None]
    sched_s = (league.get("settings") or {}).get("scheduleSettings") or {}
    reg_weeks = sched_s.get("matchupPeriodCount")
    spots = sched_s.get("playoffTeamCount")
    cur = (league.get("status") or {}).get("currentMatchupPeriod")
    schedule = None
    try:
        weeks = defaultdict(list)
        for m in league.get("schedule", []):
            mp = m.get("matchupPeriodId")
            if mp is None or reg_weeks is None or cur is None or mp > reg_weeks or mp < cur:
                continue
            h, a = (m.get("home") or {}).get("teamId"), (m.get("away") or {}).get("teamId")
            if h in id2code and a in id2code and m.get("winner", "UNDECIDED") == "UNDECIDED":
                weeks[mp].append([id2code[h], id2code[a]])
        if weeks:
            schedule = [weeks[k] for k in sorted(weeks)]
    except Exception as ex:                      # schedule is optional
        log("warning: could not read the schedule:", ex)

    # transactions: compare today's ownership with yesterday's
    iso = now.strftime("%Y-%m-%d %H:%M")
    prev_own = {p["n"]: p.get("own", "FA") for p in prev["players"]}
    adds, drops, flows = defaultdict(list), defaultdict(list), defaultdict(list)
    is_team = lambda o: o not in ("FA", "WA", "?")
    for name, new in own_now.items():
        old = prev_own.get(name, "FA")
        if old == new:
            continue
        if is_team(new) and is_team(old):
            flows[(old, new)].append(name)
        elif is_team(new):
            adds[new].append((name, old == "WA"))
        elif is_team(old):
            drops[old].append(name)
    new_tx, new_tr = [], []
    seen = set()
    for (a, b), give in list(flows.items()):
        if (a, b) in seen:
            continue
        back = flows.get((b, a), [])
        seen.add((a, b)); seen.add((b, a))
        for x, y in zip(give, back):
            new_tr.append([iso, a, x, b, y])
        for x in give[len(back):]:
            drops[a].append(x); adds[b].append((x, False))
        for y in back[len(give):]:
            drops[b].append(y); adds[a].append((y, False))
    for team in set(adds) | set(drops):
        A, D = adds.get(team, []), drops.get(team, [])
        for i in range(max(len(A), len(D))):
            add, w = A[i] if i < len(A) else ("", False)
            drop = D[i] if i < len(D) else ""
            new_tx.append([iso, team, add, drop, "W" if w else ""])
    have = {tuple(r) for r in prev.get("tx", [])}
    new_tx = [r for r in new_tx if tuple(r) not in have]
    log(f"transactions detected since the last run: {len(new_tx)} add/drop, {len(new_tr)} trades")

    # injury return dates: ESPN date > yesterday's estimate if still in the future > default for the tag
    today = now.strftime("%Y-%m-%d")
    inj, src = {}, {"espn": 0, "kept": 0, "default": 0}
    for p in players:
        if not p["tag"]:
            continue
        k = norm(p["n"]); old = prev.get("inj", {}).get(p["n"])
        e = injuries.get(k)
        if e and e["date"] and e["date"] >= today:
            inj[p["n"]] = [e["date"], "med", f"ESPN estimated return date{(' (' + e['type'] + ')') if e.get('type') else ''}"]; src["espn"] += 1
        elif old and old[0] >= today:
            inj[p["n"]] = old; src["kept"] += 1
        else:
            d = (now + dt.timedelta(days=INJ_DEFAULT_DAYS.get(p["tag"], 7))).strftime("%Y-%m-%d")
            inj[p["n"]] = [d, "low", f"No return date from ESPN; default estimate for a {p['tag']} tag"]; src["default"] += 1
    log("injury estimates:", src)

    out = dict(prev)
    out.update({"date": today, "generated": now.strftime("%Y-%m-%d %H:%M"), "stamp": now.strftime("%Y%m%d%H%M"),
                "players": players, "tx": prev.get("tx", []) + new_tx, "trades": prev.get("trades", []) + new_tr,
                "inj": inj, "tg": tg, "tg30": tg30, "window": {"days": 30, "since": d30}, "stand": stand, "schedule": schedule, "playoffSpots": spots, "regWeeks": reg_weeks,
                "rankDate": rank_label})
    if reg_weeks:
        log(f"league settings: {reg_weeks} regular-season weeks, {spots} playoff spots, {len(schedule or [])} weeks of schedule left")
    return out


def main():
    cookies = {"espn_s2": os.environ.get("ESPN_S2", ""), "SWID": os.environ.get("ESPN_SWID", "")}
    if not cookies["espn_s2"] or not cookies["SWID"]:
        raise SystemExit("The ESPN_S2 and ESPN_SWID secrets are not set in the repository settings.")
    out = build(cookies)
    DATA_PATH.write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False), encoding="utf-8")
    log("wrote", DATA_PATH, f"({DATA_PATH.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()
