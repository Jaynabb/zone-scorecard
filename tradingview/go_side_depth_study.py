# Extra GO study: long only, short only, stricter shorts, and deeper entries.
# Keeps Jay's floor of at least 2:1, and also reports 3:1. Chronological split: first 60% train, last 40% test.
# Markets: ES, SPX, NQ, NDX, GC. Styles: 1H / 4H / D and D / W / M.
# A win is total trade R above 0. Usage: python go_side_depth_study.py <data dir>
# Writes go_side_depth_report.txt next to this script.
import os, sys
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = sys.argv[1] if len(sys.argv) > 1 else "/tmp/go_data"
sys.argv = [sys.argv[0], DATA]
sys.path.insert(0, HERE)
import go_winrate_study as base
import go_winrate_60 as s60

MARKETS = ["ES", "SPX", "NQ", "NDX", "GC"]
INDEX = ["ES", "SPX", "NQ", "NDX"]
COMBOS = [
    ("60m", "4h", "1d", "Day 1H / 4H / D"),
    ("1d", "1wk", "1mo", "Longer D / W / M"),
]
MIN_TEST_N = 30


def stats(r):
    return s60.stats(r)


def fmt(st):
    return s60.fmt(st)


def load(cache):
    rows = []
    for name in MARKETS:
        for combo in COMBOS:
            print("load", name, combo[3], flush=True)
            trades = base.build_trades(name, combo, cache)
            edf = base.frame_for(name, combo[0], cache)
            e9, sig = base.ema_signal(edf)
            pack = dict(o=edf.o.to_numpy(float), h=edf.h.to_numpy(float), l=edf.l.to_numpy(float), c=edf.c.to_numpy(float), e9=e9, sig=sig, t=edf.t.to_numpy(int))
            for t in trades:
                if t["go"]:
                    t = dict(t)
                    t["bars"] = pack
                    rows.append(t)
    return rows


def impulse_span(sig):
    # Prior impulse: from the zone near edge to the furthest price reached after the zone formed, before this entry.
    bars = sig["bars"]
    h, l, t = bars["h"], bars["l"], bars["t"]
    je = int(sig["je"])
    supply = sig["side"] == "SELL"
    # walk back until price was outside the zone and find the extreme of the departure leg
    ext = sig["btm"] if supply else sig["top"]
    start = max(0, je - 80)
    for i in range(je - 1, start - 1, -1):
        if supply:
            ext = min(ext, l[i])
            if h[i] >= sig["btm"] and i < je - 1:
                break
        else:
            ext = max(ext, h[i])
            if l[i] <= sig["top"] and i < je - 1:
                break
    near = sig["btm"] if supply else sig["top"]
    span = abs(near - ext)
    return near, ext, span


def retrace_fill(sig, lo=0.38, hi=0.62, window=12):
    near, ext, span = impulse_span(sig)
    if span <= 0:
        return None
    supply = sig["side"] == "SELL"
    # retrace back from the impulse extreme toward the zone
    # demand: extreme is the high, retrace level = extreme - frac * span
    bars = sig["bars"]
    o, h, l, c = bars["o"], bars["h"], bars["l"], bars["c"]
    je = int(sig["je"])
    far = sig["top"] if supply else sig["btm"]
    for i in range(je, min(je + window, len(c))):
        if supply and c[i] > far:
            return None
        if (not supply) and c[i] < far:
            return None
        if supply:
            # price fell to ext, retrace up
            retr = (h[i] - ext) / span
            px = ext + lo * span
        else:
            retr = (ext - l[i]) / span
            px = ext - lo * span
        if retr >= lo and retr <= hi + 0.15:
            # fill at the 38% retrace if traded, else skip if already past 62% before fill
            if supply and h[i] >= px:
                return i, float(px if o[i] < px else min(o[i], ext + hi * span))
            if (not supply) and l[i] <= px:
                return i, float(px if o[i] > px else max(o[i], ext - hi * span))
        if retr > hi + 0.15:
            return None
    return None


def simulate(sig, side_ok, ny, buf, partial, entry_mode, min_rr, exit_kind):
    if not side_ok(sig):
        return None
    if ny and sig["session"] != "ny" and sig["combo"] != "Longer D / W / M":
        return None
    if entry_mode == "near":
        je, entry = int(sig["je"]), float(sig["entry"])
    elif entry_mode.startswith("depth"):
        got = s60.find_fill(sig, float(entry_mode[5:]))
        if got is None:
            return None
        je, entry = got
    elif entry_mode == "retrace":
        got = retrace_fill(sig)
        if got is None:
            return None
        je, entry = got
    else:
        return None
    supply = sig["side"] == "SELL"
    direction = -1 if supply else 1
    hgt = sig["top"] - sig["btm"]
    far = sig["top"] if supply else sig["btm"]
    stop = far - direction * buf * hgt
    risk = (entry - stop) * direction
    if risk <= 0:
        return None
    opp = sig.get("opp", np.nan)
    if exit_kind == "opp":
        rr = s60.room_r(entry, stop, opp, supply)
        if not (rr == rr and rr >= min_rr):
            return None
        target = opp
        mode = "fixed"
    elif exit_kind == "ema":
        rr = s60.room_r(entry, stop, opp, supply)
        if opp == opp and not (rr == rr and rr >= min_rr):
            return None
        if opp != opp and min_rr > 2:
            return None
        target = np.nan
        mode = "ema"
    else:
        target = entry + direction * min_rr * risk
        mode = "fixed"
    if partial:
        # runner still aims at the same minimum room
        if target != target:
            target = entry + direction * min_rr * risk
        r = s60.walk(sig, je, entry, stop, target, "ema", partial_at=1.0)
    else:
        r = s60.walk(sig, je, entry, stop, target, mode)
    return sig["t"], r


def book(signals, **kw):
    out = []
    offered = 0
    for sig in signals:
        offered += 1
        got = simulate(sig, **kw)
        if got is not None:
            out.append(got)
    return out, offered


def split_report(rows):
    if not rows:
        return stats([]), stats([]), stats([])
    times = np.array([r[0] for r in rows])
    rs = np.array([r[1] for r in rows], float)
    cut = float(np.quantile(times, 0.6))
    return stats(rs), stats(rs[times <= cut]), stats(rs[times > cut])


def main():
    base.ensure_data()
    cache = {}
    signals = load(cache)
    print("GO", len(signals), flush=True)

    def long_only(sig):
        return sig["side"] == "BUY"

    def short_only(sig):
        return sig["side"] == "SELL"

    def both(sig):
        return True

    def long_strict_short(sig):
        if sig["side"] == "BUY":
            return True
        return sig["score"] >= 16 and sig["s_trend"] == 4

    sides = [
        ("long and short", both),
        ("long only", long_only),
        ("short only", short_only),
        ("long plus stricter shorts", long_strict_short),
    ]
    markets = [
        ("index ES SPX NQ NDX", lambda s: s["sym"] in INDEX),
        ("gold GC", lambda s: s["sym"] == "GC"),
        ("all five", lambda s: True),
    ]
    styles = [
        ("1H / 4H / D", lambda s: s["combo"] == "Day 1H / 4H / D"),
        ("D / W / M", lambda s: s["combo"] == "Longer D / W / M"),
    ]
    packs = [
        ("plain", False, 0.0, False),
        ("NY session", True, 0.0, False),
        ("stop buffer 0.25", False, 0.25, False),
        ("half off at +1R", False, 0.0, True),
        ("NY and buffer and half off", True, 0.25, True),
    ]

    lines = []
    lines.append("Jay S&D extra study: side, session, buffer, partial, and deeper entries")
    lines.append("GO port on Yahoo candles. Markets: ES, SPX, NQ, NDX, GC.")
    lines.append("Floor is 2:1. A second line uses 3:1. Win = total trade R above 0.")
    lines.append("Train is the first 60 percent by time. Test is the last 40 percent.")
    lines.append("Stricter shorts means a short needs score 16 or more and trend score 4. Longs stay on the normal GO rule.")
    lines.append("Daily bars are not cut by New York hours, because a daily candle is not an intraday session.")
    lines.append("")

    # Part A: side books
    lines.append("1) Side books with a 2:1 opposing-zone or 2R floor, 9 EMA exit when room is at least 2R")
    side_rows = []
    for mname, mfn in markets:
        for stname, stfn in styles:
            uni = [s for s in signals if mfn(s) and stfn(s)]
            for sname, sfn in sides:
                for pname, ny, buf, partial in packs:
                    rows, offered = book(uni, side_ok=sfn, ny=ny, buf=buf, partial=partial, entry_mode="near", min_rr=2.0, exit_kind="ema")
                    all_s, tr, te = split_report(rows)
                    side_rows.append((mname, stname, sname, pname, offered, all_s, tr, te))
    for rec in side_rows:
        mname, stname, sname, pname, offered, all_s, tr, te = rec
        keep = pname == "plain" or (te["n"] >= MIN_TEST_N and te["avg"] == te["avg"] and tr["avg"] == tr["avg"] and te["avg"] > 0 and tr["avg"] > 0)
        if not keep:
            continue
        lines.append(f"  {mname} | {stname} | {sname} | {pname}")
        lines.append(f"    all   {fmt(all_s)}  from {offered} GO signals")
        lines.append(f"    train {fmt(tr)}")
        lines.append(f"    test  {fmt(te)}")
    lines.append("")

    lines.append("2) Deeper entries at 2:1 and 3:1, near-edge comparison included")
    depth_modes = [("near edge", "near"), ("38% into the zone", "depth0.38"), ("50% into the zone", "depth0.50"), ("38% to 62% retrace of the impulse", "retrace")]
    for mname, mfn in [("all five", lambda s: True), ("index", lambda s: s["sym"] in INDEX), ("gold GC", lambda s: s["sym"] == "GC")]:
        for stname, stfn in styles:
            uni = [s for s in signals if mfn(s) and stfn(s)]
            for dname, dmode in depth_modes:
                for min_rr in (2.0, 3.0):
                    for exit_kind, exit_name in (("ema", "9 EMA exit"), ("opp", "opposing zone")):
                        rows, offered = book(uni, side_ok=both, ny=False, buf=0.0, partial=False, entry_mode=dmode, min_rr=min_rr, exit_kind=exit_kind)
                        all_s, tr, te = split_report(rows)
                        if all_s["n"] == 0:
                            lines.append(f"  {mname} | {stname} | {dname} | {min_rr:.0f}R | {exit_name}: no fills")
                            continue
                        fill = all_s["n"] / offered if offered else 0
                        lines.append(f"  {mname} | {stname} | {dname} | min {min_rr:.0f}R | {exit_name} | fill {fill*100:.1f}% of {offered}")
                        lines.append(f"    train {fmt(tr)}")
                        lines.append(f"    test  {fmt(te)}")
    lines.append("")
    lines.append("3) Notes")
    lines.append("  A deeper entry fills less often. The fill share is printed beside each line.")
    lines.append("  jay_sd.pine defaults are not changed by this study.")
    text = "\n".join(lines) + "\n"
    path = os.path.join(HERE, "go_side_depth_report.txt")
    with open(path, "w") as f:
        f.write(text)
    print(text)
    print("wrote", path)


if __name__ == "__main__":
    main()
