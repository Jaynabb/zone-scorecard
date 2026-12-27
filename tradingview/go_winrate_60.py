# Follow-up study: can Jay S&D clear 60% wins while keeping at least 2:1, and preferably 3:1?
# Uses the same zone reader, score, and GO rules as go_winrate_study.py, with the real zone edges.
# Fixed full exits below 2R are not tested. A setup counts only when the planned target is at least
# 2 times the planned risk. A second book requires 3 times the planned risk.
# Partial exits are allowed only when the runner still aims at 2R or more.
# Chronological split: first 60% train, last 40% test. A win is total trade R above 0.
# Usage: python go_winrate_60.py <data dir>
# Writes go_winrate_60_report.txt next to this script.
import os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = sys.argv[1] if len(sys.argv) > 1 else "/tmp/go_data"
sys.argv = [sys.argv[0], DATA]
sys.path.insert(0, HERE)
import go_winrate_study as base

MARKETS = ["ES", "NQ", "GC", "SPX", "NDX"]
COMBOS = [
    ("60m", "4h", "1d", "Day 1H / 4H / D"),
    ("4h", "1d", "1wk", "Swing 4H / D / W"),
    ("1d", "1wk", "1mo", "Longer D / W / M"),
    ("15m", "60m", "4h", "15m / 1H / 4H"),
]
MIN_TEST_N = 40


def stats(r):
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n == 0:
        return dict(n=0, win=np.nan, avg=np.nan, pf=np.nan)
    wins = r[r > 0]
    loss = r[r < 0]
    pf = float(wins.sum() / abs(loss.sum())) if len(loss) and loss.sum() != 0 else (np.inf if len(wins) else np.nan)
    return dict(n=n, win=float((r > 0).mean()), avg=float(r.mean()), pf=pf)


def fmt(s):
    if s["n"] == 0:
        return "n=0"
    pf = "inf" if s["pf"] == np.inf else f"{s['pf']:.2f}"
    return f"n={s['n']} win={s['win']*100:.1f}% R={s['avg']:+.3f} pf={pf}"


def load_signals(cache):
    rows = []
    for name in MARKETS:
        for combo in COMBOS:
            print("signals", name, combo[3], flush=True)
            trades = base.build_trades(name, combo, cache)
            edf = base.frame_for(name, combo[0], cache)
            pack = dict(
                o=edf.o.to_numpy(float),
                h=edf.h.to_numpy(float),
                l=edf.l.to_numpy(float),
                c=edf.c.to_numpy(float),
                e9=base.ema_signal(edf)[0],
                sig=base.ema_signal(edf)[1],
            )
            for t in trades:
                if not t["go"]:
                    continue
                t = dict(t)
                t["bars"] = pack
                rows.append(t)
    return rows


def room_r(entry, stop, target, supply):
    direction = -1 if supply else 1
    risk = (entry - stop) * direction
    if risk <= 0 or target != target:
        return np.nan
    reward = (target - entry) * direction
    if reward <= 0:
        return np.nan
    return reward / risk


def deeper_price(sig, depth):
    hgt = sig["top"] - sig["btm"]
    if sig["side"] == "SELL":
        return sig["btm"] + depth * hgt
    return sig["top"] - depth * hgt


def find_fill(sig, depth, window=8):
    bars = sig["bars"]
    o, h, l, c = bars["o"], bars["h"], bars["l"], bars["c"]
    supply = sig["side"] == "SELL"
    px = deeper_price(sig, depth)
    far = sig["top"] if supply else sig["btm"]
    start = int(sig["je"])
    n = len(c)
    for i in range(start, min(start + window, n)):
        if supply:
            if i > start and c[i] > far:
                return None
            if h[i] >= px and o[i] <= far:
                return i, float(px if o[i] < px else o[i])
        else:
            if i > start and c[i] < far:
                return None
            if l[i] <= px and o[i] >= far:
                return i, float(px if o[i] > px else o[i])
    return None


def confirm_entry(sig, kind, window=6):
    bars = sig["bars"]
    o, h, l, c = bars["o"], bars["h"], bars["l"], bars["c"]
    supply = sig["side"] == "SELL"
    near = sig["btm"] if supply else sig["top"]
    far = sig["top"] if supply else sig["btm"]
    start = int(sig["je"])
    n = len(c)
    for i in range(start, min(start + window, n - 1)):
        if supply and c[i] > far:
            return None
        if (not supply) and c[i] < far:
            return None
        ok = False
        if kind == "reject":
            ok = (c[i] < near and c[i] < o[i]) if supply else (c[i] > near and c[i] > o[i])
        elif kind == "engulf" and i > 0:
            if supply:
                ok = c[i] < o[i] and o[i] >= c[i - 1] and c[i] <= o[i - 1] and c[i] < near
            else:
                ok = c[i] > o[i] and o[i] <= c[i - 1] and c[i] >= o[i - 1] and c[i] > near
        elif kind == "ema":
            want = -1 if supply else 1
            ok = bars["sig"][i] == want and bars["sig"][i - 1] != want
        if ok:
            return i + 1, float(o[i + 1])
    return None


def walk(sig, je, entry, stop, target, mode, partial_at=np.nan, be_at=1.0):
    supply = sig["side"] == "SELL"
    direction = -1 if supply else 1
    risk = (entry - stop) * direction
    bars = sig["bars"]
    h, l, c, e9 = bars["h"], bars["l"], bars["c"], bars["e9"]
    if risk <= 0 or je >= len(c):
        return np.nan
    end = min(je + 400, len(c))
    banked = 0.0
    left = 1.0
    st = stop
    armed = False
    partial_done = False
    target_r = np.nan
    if target == target:
        target_r = ((target - entry) * direction) / risk
    for i in range(je, end):
        fav_px = h[i] if direction == 1 else l[i]
        adv_px = l[i] if direction == 1 else h[i]
        fav = max((c[i] - entry) * direction, 0.0) / risk if i == je else ((fav_px - entry) * direction) / risk
        adv = ((adv_px - entry) * direction) / risk
        stop_r = ((st - entry) * direction) / risk
        # if the stop is reachable on this bar, take it before any profit
        if adv <= stop_r:
            return banked + left * stop_r
        if (not partial_done) and partial_at == partial_at and fav >= partial_at:
            banked += 0.5 * partial_at
            left = 0.5
            partial_done = True
            st = entry
            armed = True
        if target_r == target_r and fav >= target_r:
            return banked + left * target_r
        if mode == "ema":
            if armed and i > je and ((c[i] < e9[i]) if direction == 1 else (c[i] > e9[i])):
                return banked + left * ((c[i] - entry) * direction) / risk
            if (not armed) and fav >= be_at:
                armed = True
                st = entry
    last = end - 1
    return banked + left * ((c[last] - entry) * direction) / risk


def planned_target(sig, entry, stop, kind, min_rr):
    supply = sig["side"] == "SELL"
    direction = -1 if supply else 1
    risk = (entry - stop) * direction
    if risk <= 0:
        return None
    opp = sig.get("opp", np.nan)
    if kind == "2r":
        return entry + direction * 2.0 * risk
    if kind == "3r":
        return entry + direction * 3.0 * risk
    if kind == "opp":
        rr = room_r(entry, stop, opp, supply)
        if rr == rr and rr >= min_rr:
            return opp
        return None
    if kind == "ema":
        # the 9 EMA exit has no fixed target, so the setup still needs room of min_rr to the opposing zone
        rr = room_r(entry, stop, opp, supply)
        if rr == rr and rr >= min_rr:
            return np.nan
        # if there is no opposing zone, allow the trade only when min_rr is 2 and the live plan uses 5R room
        if opp != opp and min_rr <= 2:
            return np.nan
        return None
    return None


def run_rule(signals, rule):
    rows = []
    offered = 0
    filled = 0
    for sig in signals:
        if not rule["keep"](sig):
            continue
        offered += 1
        entry_kind = rule["entry"]
        if entry_kind == "near":
            je = int(sig["je"])
            entry = float(sig["entry"])
        elif entry_kind.startswith("depth"):
            got = find_fill(sig, float(entry_kind[5:]))
            if got is None:
                continue
            je, entry = got
        else:
            got = confirm_entry(sig, entry_kind)
            if got is None:
                continue
            je, entry = got
        filled += 1
        supply = sig["side"] == "SELL"
        direction = -1 if supply else 1
        hgt = sig["top"] - sig["btm"]
        far = sig["top"] if supply else sig["btm"]
        stop = far - direction * rule["buffer"] * hgt
        if (entry - stop) * direction <= 0:
            continue
        target = planned_target(sig, entry, stop, rule["exit"], rule["min_rr"])
        if target is None:
            continue
        mode = "ema" if rule["exit"] == "ema" or rule.get("partial") else "fixed"
        # partial runner still needs the planned target to be at least min_rr
        if rule.get("partial"):
            opp_ok = planned_target(sig, entry, stop, "opp", rule["min_rr"])
            fixed = entry + direction * rule["min_rr"] * ((entry - stop) * direction)
            target = opp_ok if opp_ok is not None else fixed
            mode = "ema"
        r = walk(sig, je, entry, stop, target, mode, partial_at=rule.get("partial_at", np.nan), be_at=rule.get("be_at", 1.0))
        rows.append((sig["t"], r))
    return rows, offered, filled


def main():
    base.ensure_data()
    cache = {}
    signals = load_signals(cache)
    print("GO signals", len(signals), flush=True)

    universes = {
        "1H ES NQ GC": lambda s: s["combo"] == "Day 1H / 4H / D" and s["sym"] in ("ES", "NQ", "GC"),
        "1H all five": lambda s: s["combo"] == "Day 1H / 4H / D",
        "4H all five": lambda s: s["combo"] == "Swing 4H / D / W",
        "Daily all five": lambda s: s["combo"] == "Longer D / W / M",
        "Daily GC NQ NDX": lambda s: s["combo"] == "Longer D / W / M" and s["sym"] in ("GC", "NQ", "NDX"),
        "15m all five": lambda s: s["combo"] == "15m / 1H / 4H",
    }
    filters = [
        ("all GO", lambda s: True),
        ("gap away", lambda s: s["gap"]),
        ("New York hours", lambda s: s["session"] == "ny"),
        ("score 16+", lambda s: s["score"] >= 16),
        ("trend 4 and purity 4", lambda s: s["s_trend"] == 4 and s["s_pur"] == 4),
        ("gap away and New York", lambda s: s["gap"] and s["session"] == "ny"),
    ]
    entries = ["near", "depth0.25", "depth0.33", "depth0.50", "reject", "engulf"]
    exits = ["2r", "3r", "opp", "ema"]
    buffers = [0.0, 0.25]

    rules = []
    for fname, fkeep in filters:
        for entry in entries:
            for exit_kind in exits:
                for buf in buffers:
                    for min_rr in (2.0, 3.0):
                        # a fixed 2R target cannot satisfy a 3R minimum
                        if exit_kind == "2r" and min_rr > 2:
                            continue
                        if exit_kind == "3r" and min_rr > 3:
                            continue
                        rules.append(
                            dict(
                                name=f"{fname}, {entry}, buffer {buf}, exit {exit_kind}, min {min_rr:.0f}R",
                                entry=entry,
                                buffer=buf,
                                exit=exit_kind,
                                min_rr=min_rr,
                                keep=fkeep,
                            )
                        )
            # partial at 1R, runner to at least min_rr
            for buf in buffers:
                for min_rr in (2.0, 3.0):
                    rules.append(
                        dict(
                            name=f"{fname}, {entry}, buffer {buf}, half off at 1R, runner min {min_rr:.0f}R",
                            entry=entry,
                            buffer=buf,
                            exit="opp",
                            min_rr=min_rr,
                            partial=True,
                            partial_at=1.0,
                            keep=fkeep,
                        )
                    )

    lines = []
    lines.append("Jay S&D follow-up: 60% wins at 2:1 or better")
    lines.append("Same GO port as go_winrate_study.py, using the real zone edges.")
    lines.append("Markets: ES, NQ, GC, SPX, NDX. Gold is GC=F.")
    lines.append("Jay wants at least 2:1, and 3:1 when possible. Full exits below 2R are not tested.")
    lines.append("A setup is kept only when the planned target is at least 2R or at least 3R from the entry to the stop.")
    lines.append("A partial takes half off at +1R only when the runner still aims at 2R or 3R.")
    lines.append("Win = total trade R above 0. Train is the first 60 percent by time. Test is the last 40 percent.")
    lines.append(f"A 60% result counts only if train and test win rate are both above 60%, both have R above 0, and test N is at least {MIN_TEST_N}.")
    lines.append("")

    hits = []
    best2 = []
    best3 = []
    # Pre-split universes
    for uni_name, uni_fn in universes.items():
        uni = [s for s in signals if uni_fn(s)]
        print("universe", uni_name, len(uni), "rules", len(rules), flush=True)
        if len(uni) < 20:
            continue
        cut = float(np.quantile([s["t"] for s in uni], 0.6))
        for rule in rules:
            rows, offered, filled = run_rule(uni, rule)
            if len(rows) < 10:
                continue
            times = np.array([r[0] for r in rows])
            rs = np.array([r[1] for r in rows], float)
            st_tr = stats(rs[times <= cut])
            st_te = stats(rs[times > cut])
            if st_te["n"] < MIN_TEST_N or st_tr["n"] < 20:
                continue
            rec = dict(uni=uni_name, rule=rule["name"], min_rr=rule["min_rr"], fill=(filled / offered if offered else 0), offered=offered, train=st_tr, test=st_te)
            if st_tr["avg"] > 0 and st_te["avg"] > 0:
                (best3 if rule["min_rr"] >= 3 else best2).append(rec)
                if st_tr["win"] > 0.60 and st_te["win"] > 0.60:
                    hits.append(rec)

    def dump(title, rows, n=12):
        lines.append(title)
        if not rows:
            lines.append("  None.")
            lines.append("")
            return
        rows = sorted(rows, key=lambda r: (r["test"]["win"], r["test"]["avg"]), reverse=True)
        for r in rows[:n]:
            lines.append(f"  {r['uni']} | {r['rule']}")
            lines.append(f"    kept {r['fill']*100:.1f}% of {r['offered']} filtered GO signals")
            lines.append(f"    train {fmt(r['train'])}")
            lines.append(f"    test  {fmt(r['test'])}")
        lines.append("")

    dump("1) Rules with at least 2:1 that cleared 60% wins and positive R on train and test", [h for h in hits if h["min_rr"] < 3])
    dump("2) Rules with at least 3:1 that cleared 60% wins and positive R on train and test", [h for h in hits if h["min_rr"] >= 3])
    dump("3) Highest test win rate at 2:1 or better, positive R on train and test, test N at least 40", best2)
    dump("4) Highest test win rate at 3:1 or better, positive R on train and test, test N at least 40", best3)

    lines.append("5) Plain reading")
    if not hits:
        lines.append("  No tested rule reached 60% wins with positive R on both train and test at 2:1 or 3:1, with test N at least 40.")
    else:
        lines.append("  At least one rule cleared the 60% bar. See sections 1 and 2. Treat a wide search with care.")
    if best2:
        b = sorted(best2, key=lambda r: r["test"]["win"], reverse=True)[0]
        lines.append(f"  Best profitable 2:1 test win rate: {b['test']['win']*100:.1f}% at {b['test']['avg']:+.3f}R, n={b['test']['n']}. {b['uni']} | {b['rule']}")
    if best3:
        b = sorted(best3, key=lambda r: r["test"]["win"], reverse=True)[0]
        lines.append(f"  Best profitable 3:1 test win rate: {b['test']['win']*100:.1f}% at {b['test']['avg']:+.3f}R, n={b['test']['n']}. {b['uni']} | {b['rule']}")
    lines.append("  jay_sd.pine defaults were not changed.")
    lines.append("")
    lines.append("6) Fixed 2R and 3R baselines, near edge, stop at the far edge")
    for uni_name, uni_fn in universes.items():
        if uni_name not in ("1H all five", "1H ES NQ GC", "Daily all five", "4H all five"):
            continue
        uni = [s for s in signals if uni_fn(s)]
        if len(uni) < 20:
            continue
        cut = float(np.quantile([s["t"] for s in uni], 0.6))
        for exit_kind, min_rr in (("2r", 2.0), ("3r", 3.0), ("opp", 2.0), ("opp", 3.0), ("ema", 3.0)):
            rule = dict(entry="near", buffer=0.0, exit=exit_kind, min_rr=min_rr, keep=lambda z: True)
            got, offered, filled = run_rule(uni, rule)
            if not got:
                continue
            times = np.array([r[0] for r in got])
            rs = np.array([r[1] for r in got], float)
            lines.append(f"  {uni_name} | exit {exit_kind} min {min_rr:.0f}R")
            lines.append(f"    train {fmt(stats(rs[times <= cut]))}")
            lines.append(f"    test  {fmt(stats(rs[times > cut]))}")
    text = "\n".join(lines) + "\n"
    path = os.path.join(HERE, "go_winrate_60_report.txt")
    with open(path, "w") as f:
        f.write(text)
    print(text)
    print("wrote", path)


if __name__ == "__main__":
    main()
