"""Offline self-test: feeds refresh.build() made-up ESPN responses shaped like the real ones.
Run:  python scripts/test_refresh.py     (no network, no cookies)"""
import json, os, random, shutil, sys, tempfile, copy
from pathlib import Path
here = Path(__file__).resolve().parent
tmp = Path(tempfile.mkdtemp()); (tmp / "docs").mkdir()
shutil.copy(here.parent / "docs" / "data.json", tmp / "docs" / "data.json"); shutil.copy(here.parent / "rankings.txt", tmp / "rankings.txt")
os.environ["REFRESH_ROOT"] = str(tmp); sys.path.insert(0, str(here))
import refresh
prev = json.loads((tmp / "docs" / "data.json").read_text())
random.seed(3)
TEAM_ID = {"ASS": 1, "FRSH": 2, "BBF": 3, "SAKU": 4, "BBC": 5, "MANZ": 6, "PDP": 7, "MTL": 8, "LP": 9, "1+1": 10, "C3DT": 11, "AZZ": 12}
nhl_ids = {c: 100 + i for i, c in enumerate(sorted({p["nhl"] for p in prev["players"] if p["nhl"] and p["nhl"] != "FA"}))}
SKID = {"gp": "32", "g": "13", "a": "14", "ppp": "18", "shp": "19", "sog": "29", "hit": "31", "blk": "16"}   # made-up ids
GKID = {"gp": "0", "w": "1", "ga": "4", "sv": "6", "so": "7", "otl": "9"}
mut = copy.deepcopy(prev["players"])
byn = {p["n"]: p for p in mut}
# day-later changes: stats grow, a waiver claim, a drop, a trade, one injury tag removed
for p in mut:
    if p["gp"] > 0 and p["pos"] != "G":
        p["gp"] += 1; p["g"] += 1; p["pts"] = round(p["pts"] + 2.0 + .1 * 3 + .1 * 1 + .5 * 1 + 0, 1); p["sog"] += 3; p["hit"] += 1; p["blk"] += 1
fa = [p for p in mut if p["own"] == "FA" and p["gp"] > 20 and p["pos"] == "F"][:3]
wa = [p for p in mut if p["own"] == "WA"][:1]
ros = [p for p in mut if p["own"] == "ASS" and p["pos"] == "F" and not p["tag"]][:2]
fa[0]["own"] = "ASS"; ros[0]["own"] = "FA"                       # Hugh Jass: add fa[0], drop ros[0]
if wa: wa[0]["own"] = "MTL"                                      # waiver claim
a_pl = [p for p in mut if p["own"] == "SAKU" and p["pos"] == "D"][0]; b_pl = [p for p in mut if p["own"] == "LP" and p["pos"] == "D"][0]
a_pl["own"], b_pl["own"] = "LP", "SAKU"                          # trade
healed = [p for p in mut if p["tag"]][0]; healed["tag"] = ""
def espn_player(p):
    ids = GKID if p["pos"] == "G" else SKID; stats = {"15": 3, "99": random.random()}
    if p["gp"] > 0:
        for c, i in ids.items(): stats[i] = p.get(c, 0)
    status = "WAIVERS" if p["own"] == "WA" else "FREEAGENT" if p["own"] == "FA" else "ONTEAM"
    return {"id": abs(hash(p["n"])) % 10**6, "status": status, "onTeamId": TEAM_ID.get(p["own"], 0),
            "player": {"fullName": p["n"], "defaultPositionId": 5 if p["pos"] == "G" else 4 if p["pos"] == "D" else random.choice([1, 2, 3]),
                       "proTeamId": nhl_ids.get(p["nhl"], 0), "injuryStatus": {"IR": "INJURY_RESERVE", "DTD": "DAY_TO_DAY", "O": "OUT"}.get(p["tag"], "ACTIVE"),
                       "stats": [{"seasonId": 2027, "statSourceId": 0, "statSplitTypeId": 0, "stats": stats, "appliedTotal": p["pts"]},
                                 {"seasonId": 2027, "statSourceId": 1, "statSplitTypeId": 0, "stats": {}, "appliedTotal": 0}]}}
players = [espn_player(p) for p in mut]
teams = [{"id": i, "abbrev": c, "name": c, "record": {"overall": {"wins": 6, "losses": 5, "pointsFor": 1200.5, "pointsAgainst": 1100.25}}} for c, i in TEAM_ID.items()]
sched = []
codes = list(TEAM_ID)
for wk in range(12, 23):
    order = codes[wk % 12:] + codes[:wk % 12]
    for k in range(6): sched.append({"matchupPeriodId": wk, "home": {"teamId": TEAM_ID[order[k]]}, "away": {"teamId": TEAM_ID[order[11 - k]]}, "winner": "UNDECIDED"})
league = {"teams": teams, "status": {"currentMatchupPeriod": 12}, "settings": {"scheduleSettings": {"matchupPeriodCount": 22, "playoffTeamCount": 8}}, "schedule": sched}
tg = {k: v + 1 for k, v in prev["tg"].items()}
tagged = [p for p in mut if p["tag"]]
inj = {refresh.norm(tagged[0]["n"]): {"date": "2099-01-01", "status": "Out", "type": "Lower Body"}}
out = refresh.build(None, league, players, tg, inj)
fails = []
def ok(c, m):
    if not c: fails.append(m)
ok(len(out["players"]) >= 300, "players")
o = {p["n"]: p for p in out["players"]}
for p in mut:
    if p["gp"] > 0:
        q = o.get(p["n"]); ok(q is not None, "missing " + p["n"])
        if q: ok(q["gp"] == p["gp"] and abs(q["pts"] - p["pts"]) < .06 and q["own"] == p["own"] and q["pos"] == p["pos"] and q["nhl"] == p["nhl"], "mismatch " + p["n"])
newtx = out["tx"][len(prev["tx"]):]; newtr = out["trades"][len(prev["trades"]):]
ok(any(t[1] == "ASS" and t[2] == fa[0]["n"] and t[3] == ros[0]["n"] for t in newtx), "add/drop pair not detected: " + str(newtx[:5]))
if wa: ok(any(t[1] == "MTL" and t[2] == wa[0]["n"] and t[4] == "W" for t in newtx), "waiver claim not flagged")
ok(len(newtr) == 1 and {newtr[0][1], newtr[0][3]} == {"SAKU", "LP"}, "trade not detected: " + str(newtr))
ok(out["inj"][tagged[0]["n"]][0] == "2099-01-01", "ESPN return date not used")
ok(healed["n"] not in out["inj"], "healed player still has an injury entry")
ok(out["stand"]["ASS"] == [6, 5, 1200.5, 1100.2, None] or out["stand"]["ASS"][:2] == [6, 5], "standings")
ok(out["schedule"] and len(out["schedule"]) == 11 and out["playoffSpots"] == 8 and out["regWeeks"] == 22, "schedule/settings")
ok(out["tg"]["EDM"] == prev["tg"]["EDM"] + 1 and all(p["T"] == out["tg"].get(p["nhl"], 0) for p in out["players"]), "games played")
ok(out["players"][0]["r11"] is not None or any(p["r11"] for p in out["players"]), "rankings")
(tmp / "out.json").write_text(json.dumps(out)); print("OUTPUT:", tmp / "out.json")
print("FAILURES:", fails if fails else "none")
sys.exit(1 if fails else 0)
