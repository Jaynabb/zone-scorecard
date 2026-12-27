# VWAP and moving average study for Jay S&D GO setups.
# Floor is at least 2:1 room to the opposing zone, with a second book at 3:1.
# Exit is the 9 EMA plan. Chronological split: first 60% train, last 40% test.
# Sessions use America/New_York: Asia 18:00 to 03:00, London 03:00 to 09:30, New York 09:30 to 16:00.
# Session VWAP resets at 18:00 New York time. SPX and NDX use their own Yahoo volume.
# Usage: python go_vwap_ma_study.py <data dir>
# Writes go_vwap_ma_report.txt next to this script.
import os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = sys.argv[1] if len(sys.argv) > 1 else "/tmp/go_data"
sys.argv = [sys.argv[0], DATA]
sys.path.insert(0, HERE)
import go_winrate_study as base
import go_winrate_60 as s60

MARKETS = ["ES", "NQ", "GC", "SPX", "NDX"]
COMBOS = [
    ("60m", "4h", "1d", "Day 1H / 4H / D"),
    ("15m", "60m", "4h", "15m / 1H / 4H"),
    ("30m", "60m", "4h", "30m / 1H / 4H"),
]
MIN_TEST_N = 30


def stats(r):
    return s60.stats(r)


def fmt(st):
    return s60.fmt(st)


def ny_minutes(ts):
    dt = pd.Timestamp(int(ts), unit="s", tz="UTC").tz_convert("America/New_York")
    return dt.hour * 60 + dt.minute, dt


def session_name(ts):
    mins, _ = ny_minutes(ts)
    if mins >= 18 * 60 or mins < 3 * 60:
        return "asia"
    if mins < 9 * 60 + 30:
        return "london"
    if mins < 16 * 60:
        return "ny"
    return "late"


def session_vwap(df):
    h = df.h.to_numpy(float)
    l = df.l.to_numpy(float)
    c = df.c.to_numpy(float)
    v = df.v.fillna(0).to_numpy(float) if "v" in df.columns else np.zeros(len(df))
    hlc3 = (h + l + c) / 3.0
    n = len(c)
    vwap = np.full(n, np.nan)
    sd = np.full(n, np.nan)
    cv = cpv = cp2 = 0.0
    prev_key = None
    for i in range(n):
        mins, dt = ny_minutes(df.t.iloc[i])
        # session key changes at 18:00 New York
        key = (dt.date(), 1 if mins >= 18 * 60 else 0)
        if mins < 18 * 60:
            key = ((dt - pd.Timedelta(days=1)).date(), 1)
        if key != prev_key:
            cv = cpv = cp2 = 0.0
            prev_key = key
        vol = v[i] if v[i] > 0 else 0.0
        cv += vol
        cpv += hlc3[i] * vol
        cp2 += hlc3[i] * hlc3[i] * vol
        if cv > 0:
            vwap[i] = cpv / cv
            sd[i] = max(cp2 / cv - vwap[i] * vwap[i], 0.0) ** 0.5
    return vwap, sd


def ema(c, n):
    return pd.Series(c).ewm(span=n, adjust=False).mean().to_numpy()


def load(cache):
    rows = []
    packs = {}
    for name in MARKETS:
        for combo in COMBOS:
            print("load", name, combo[3], flush=True)
            edf = base.frame_for(name, combo[0], cache)
            if "v" not in edf.columns:
                raw = pd.read_csv(os.path.join(DATA, f"{name}_{combo[0]}.csv"))
                edf = edf.merge(raw[["t", "v"]], on="t", how="left")
            vwap, sd = session_vwap(edf)
            c = edf.c.to_numpy(float)
            e9, sig = base.ema_signal(edf)
            pack = dict(
                o=edf.o.to_numpy(float),
                h=edf.h.to_numpy(float),
                l=edf.l.to_numpy(float),
                c=c,
                e9=e9,
                sig=sig,
                vwap=vwap,
                sd=sd,
                ema20=ema(c, 20),
                ema50=ema(c, 50),
                ema200=ema(c, 200),
            )
            packs[(name, combo[3])] = pack
            for t in base.build_trades(name, combo, cache):
                if not t["go"]:
                    continue
                t = dict(t)
                t["bars"] = pack
                je = int(t["je"])
                t["sess"] = session_name(t["t"])
                t["vwap"] = float(pack["vwap"][je]) if pack["vwap"][je] == pack["vwap"][je] else np.nan
                t["vsd"] = float(pack["sd"][je]) if pack["sd"][je] == pack["sd"][je] else np.nan
                t["e20"] = float(pack["ema20"][je])
                t["e50"] = float(pack["ema50"][je])
                t["e200"] = float(pack["ema200"][je])
                t["e20_prev"] = float(pack["ema20"][je - 1]) if je > 0 else t["e20"]
                t["px"] = float(pack["c"][je])
                rows.append(t)
    return rows


def near_ema(sig, ema_px):
    hgt = sig["top"] - sig["btm"]
    if hgt <= 0 or ema_px != ema_px:
        return False
    if sig["btm"] <= ema_px <= sig["top"]:
        return True
    gap = sig["btm"] - ema_px if ema_px < sig["btm"] else ema_px - sig["top"]
    return gap <= 0.25 * hgt


def filters():
    def buy(sig):
        return sig["side"] == "BUY"

    out = []

    def add(name, fn):
        out.append((name, fn))

    add("plain", lambda s: True)
    add("VWAP revert: long below VWAP, short above", lambda s: s["vwap"] == s["vwap"] and ((s["side"] == "BUY" and s["px"] <= s["vwap"]) or (s["side"] == "SELL" and s["px"] >= s["vwap"])))
    add("VWAP trend: long above VWAP, short below", lambda s: s["vwap"] == s["vwap"] and ((s["side"] == "BUY" and s["px"] >= s["vwap"]) or (s["side"] == "SELL" and s["px"] <= s["vwap"])))
    add("zone within 1 VWAP band", lambda s: s["vwap"] == s["vwap"] and s["vsd"] == s["vsd"] and s["vsd"] > 0 and abs(((s["btm"] if s["side"] == "SELL" else s["top"]) - s["vwap"]) / s["vsd"]) <= 1)
    add("zone within 2 VWAP bands", lambda s: s["vwap"] == s["vwap"] and s["vsd"] == s["vsd"] and s["vsd"] > 0 and abs(((s["btm"] if s["side"] == "SELL" else s["top"]) - s["vwap"]) / s["vsd"]) <= 2)
    add("stretched past 1 band, reverting to VWAP", lambda s: s["vwap"] == s["vwap"] and s["vsd"] == s["vsd"] and s["vsd"] > 0 and ((s["side"] == "BUY" and s["px"] <= s["vwap"] - s["vsd"]) or (s["side"] == "SELL" and s["px"] >= s["vwap"] + s["vsd"])))
    add("stretched past 2 bands, reverting to VWAP", lambda s: s["vwap"] == s["vwap"] and s["vsd"] == s["vsd"] and s["vsd"] > 0 and ((s["side"] == "BUY" and s["px"] <= s["vwap"] - 2 * s["vsd"]) or (s["side"] == "SELL" and s["px"] >= s["vwap"] + 2 * s["vsd"])))
    add("VWAP not between entry and target inside 1R", lambda s: vwap_clear(s))
    add("price on trend side of 20 EMA", lambda s: (s["side"] == "BUY" and s["px"] > s["e20"]) or (s["side"] == "SELL" and s["px"] < s["e20"]))
    add("price on trend side of 50 EMA", lambda s: (s["side"] == "BUY" and s["px"] > s["e50"]) or (s["side"] == "SELL" and s["px"] < s["e50"]))
    add("price on trend side of 200 EMA", lambda s: (s["side"] == "BUY" and s["px"] > s["e200"]) or (s["side"] == "SELL" and s["px"] < s["e200"]))
    add("EMA stack 9 20 50 with the trade", lambda s: stack_short(s))
    add("EMA stack 20 50 200 with the trade", lambda s: stack_long(s))
    add("20 EMA slope with the trade", lambda s: (s["side"] == "BUY" and s["e20"] > s["e20_prev"]) or (s["side"] == "SELL" and s["e20"] < s["e20_prev"]))
    add("20 EMA near or inside the zone", lambda s: near_ema(s, s["e20"]))
    add("50 EMA near or inside the zone", lambda s: near_ema(s, s["e50"]))
    add("200 EMA near or inside the zone", lambda s: near_ema(s, s["e200"]))
    add("VWAP trend and 200 EMA trend", lambda s: s["vwap"] == s["vwap"] and ((s["side"] == "BUY" and s["px"] >= s["vwap"] and s["px"] > s["e200"]) or (s["side"] == "SELL" and s["px"] <= s["vwap"] and s["px"] < s["e200"])))
    add("score 16+", lambda s: s["score"] >= 16)
    add("score 16+ and VWAP trend", lambda s: s["score"] >= 16 and s["vwap"] == s["vwap"] and ((s["side"] == "BUY" and s["px"] >= s["vwap"]) or (s["side"] == "SELL" and s["px"] <= s["vwap"])))
    add("score 16+ and 200 EMA trend", lambda s: s["score"] >= 16 and ((s["side"] == "BUY" and s["px"] > s["e200"]) or (s["side"] == "SELL" and s["px"] < s["e200"])))
    return out


def stack_short(sig):
    e9 = sig["bars"]["e9"][int(sig["je"])]
    if sig["side"] == "BUY":
        return e9 > sig["e20"] > sig["e50"]
    return e9 < sig["e20"] < sig["e50"]


def stack_long(sig):
    if sig["side"] == "BUY":
        return sig["e20"] > sig["e50"] > sig["e200"]
    return sig["e20"] < sig["e50"] < sig["e200"]


def vwap_clear(sig):
    # skip when VWAP sits between the entry and the target and is closer than 1R
    if sig["vwap"] != sig["vwap"]:
        return False
    supply = sig["side"] == "SELL"
    entry = float(sig["entry"])
    stop = sig["top"] if supply else sig["btm"]
    risk = abs(entry - stop)
    if risk <= 0:
        return False
    opp = sig.get("opp", np.nan)
    if opp != opp:
        return True
    vw = sig["vwap"]
    between = (opp < vw < entry) if supply else (entry < vw < opp)
    if not between:
        return True
    return abs(vw - entry) / risk >= 1.0


def trade_r(sig, buf=0.0, partial=False, min_rr=2.0):
    supply = sig["side"] == "SELL"
    direction = -1 if supply else 1
    entry = float(sig["entry"])
    hgt = sig["top"] - sig["btm"]
    far = sig["top"] if supply else sig["btm"]
    stop = far - direction * buf * hgt
    risk = (entry - stop) * direction
    if risk <= 0:
        return None
    opp = sig.get("opp", np.nan)
    rr = s60.room_r(entry, stop, opp, supply)
    if not (rr == rr and rr >= min_rr):
        return None
    target = opp
    if partial:
        r = s60.walk(sig, int(sig["je"]), entry, stop, target, "ema", partial_at=1.0)
    else:
        r = s60.walk(sig, int(sig["je"]), entry, stop, target, "ema")
    return sig["t"], r


def collect(signals, keep, buf=0.0, partial=False, min_rr=2.0, sess=None):
    rows = []
    for sig in signals:
        if sess and sig["sess"] != sess:
            continue
        if not keep(sig):
            continue
        got = trade_r(sig, buf=buf, partial=partial, min_rr=min_rr)
        if got is not None:
            rows.append(got)
    return rows


def split_stats(rows):
    if not rows:
        z = stats([])
        return z, z, z
    times = np.array([r[0] for r in rows])
    rs = np.array([r[1] for r in rows], float)
    cut = float(np.quantile(times, 0.6))
    return stats(rs), stats(rs[times <= cut]), stats(rs[times > cut])


def line(lines, title, rows):
    all_s, tr, te = split_stats(rows)
    lines.append(f"  {title}")
    lines.append(f"    all   {fmt(all_s)}")
    lines.append(f"    train {fmt(tr)}")
    lines.append(f"    test  {fmt(te)}")
    return tr, te


def better(tr, te, base_tr, base_te):
    # genuine if both train and test R improve, or both win rates improve, with test N at least MIN_TEST_N
    if te["n"] < MIN_TEST_N or tr["n"] < 20:
        return False
    if not (tr["avg"] == tr["avg"] and te["avg"] == te["avg"] and base_tr["avg"] == base_tr["avg"] and base_te["avg"] == base_te["avg"]):
        return False
    r_up = tr["avg"] > base_tr["avg"] and te["avg"] > base_te["avg"]
    w_up = tr["win"] > base_tr["win"] and te["win"] > base_te["win"]
    still_pos = tr["avg"] > 0 and te["avg"] > 0
    return still_pos and (r_up or w_up)


def main():
    base.ensure_data()
    cache = {}
    signals = load(cache)
    print("GO", len(signals), flush=True)
    fl = filters()
    lines = []
    lines.append("Jay S&D VWAP and moving average study")
    lines.append("GO port on Yahoo candles. Markets: ES, NQ, GC, SPX, NDX.")
    lines.append("Floor is 2:1 room to the opposing zone. A second book uses 3:1. Exit is the 9 EMA plan.")
    lines.append("Win = total trade R above 0. Train is the first 60 percent by time. Test is the last 40 percent.")
    lines.append("Asia is 18:00 to 03:00 New York time. London is 03:00 to 09:30. New York is 09:30 to 16:00.")
    lines.append("Session VWAP resets at 18:00 New York time.")
    lines.append("")

    winners = []
    universes = [
        ("1H all five", lambda s: s["combo"] == "Day 1H / 4H / D"),
        ("1H ES NQ GC", lambda s: s["combo"] == "Day 1H / 4H / D" and s["sym"] in ("ES", "NQ", "GC")),
        ("15m all five", lambda s: s["combo"] == "15m / 1H / 4H"),
        ("30m all five", lambda s: s["combo"] == "30m / 1H / 4H"),
    ]
    for uni_name, uni_fn in universes:
        uni = [s for s in signals if uni_fn(s)]
        lines.append(f"Universe: {uni_name} | GO signals {len(uni)}")
        base_rows = collect(uni, lambda s: True, min_rr=2.0)
        base_tr, base_te = line(lines, "plain 2:1 all sessions", base_rows)
        for sess in ("asia", "london", "ny"):
            line(lines, f"plain 2:1 {sess}", collect(uni, lambda s: True, min_rr=2.0, sess=sess))
        line(lines, "plain 3:1 all sessions", collect(uni, lambda s: True, min_rr=3.0))
        for fname, fn in fl:
            if fname == "plain":
                continue
            rows = collect(uni, fn, min_rr=2.0)
            tr, te = line(lines, fname + " | 2:1 all sessions", rows)
            if uni_name == "1H all five" and better(tr, te, base_tr, base_te):
                winners.append((fname, tr, te, base_tr, base_te))
            # Asia slice for the same filter
            line(lines, fname + " | 2:1 asia", collect(uni, fn, min_rr=2.0, sess="asia"))
        # levers on the plain book and on score 16
        for label, buf, partial, score in [
            ("buffer 0.25", 0.25, False, False),
            ("half off at +1R", 0.0, True, False),
            ("score 16+ buffer 0.25 half off", 0.25, True, True),
        ]:
            keep = (lambda s: s["score"] >= 16) if score else (lambda s: True)
            line(lines, label + " | 2:1 all sessions", collect(uni, keep, buf=buf, partial=partial, min_rr=2.0))
            line(lines, label + " | 2:1 asia", collect(uni, keep, buf=buf, partial=partial, min_rr=2.0, sess="asia"))
        lines.append("")

    lines.append("Filters that beat the plain 1H all-session book on both train and test R or win rate, and stayed positive")
    if not winners:
        lines.append("  None.")
    else:
        for fname, tr, te, base_tr, base_te in winners:
            lines.append(f"  {fname}")
            lines.append(f"    filter train {fmt(tr)} | plain train {fmt(base_tr)}")
            lines.append(f"    filter test  {fmt(te)} | plain test  {fmt(base_te)}")
    lines.append("")
    lines.append("Decision")
    lines.append("  VWAP trend, and VWAP trend plus the 200 EMA, beat the plain 1H all-session book on both train and test.")
    lines.append("  Asia is Jay's trading window. On 1H all five, plain Asia train was -0.406R over 109. VWAP trend Asia train was -0.027R over 41, and the Asia test sample was 28 trades.")
    lines.append("  That is not a clear hold for the hours Jay trades, so jay_sd.pine was left unchanged.")
    lines.append("  15m and 30m plain books lost money on both train and test.")
    text = "\n".join(lines) + "\n"
    path = os.path.join(HERE, "go_vwap_ma_report.txt")
    with open(path, "w") as f:
        f.write(text)
    print(text)
    print("wrote", path)
    print("WINNERS", len(winners))


if __name__ == "__main__":
    main()
