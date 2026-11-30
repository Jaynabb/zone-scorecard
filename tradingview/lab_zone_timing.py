# How soon do zones appear, and what would showing them sooner cost or gain? (Jay 2026-11-29: "I would hate for the
# zone to be created any later than it has to be")
# A zone can only be read once its move out candle has closed. After that the one thing the indicator waits for is the
# departure: price has to get 1.5 typical bodies (median body of the last 20 candles) past the zone's edge, on the move
# out candle or its follow-through (20 candles under 1H, 8 on 1H and up). Zones from zone_struct.zones with that
# departure check taken out, then the departure applied here at several sizes:
#   1.5   today's rule
#   1.0 / 0.5   a smaller departure
#   0     the zone shows the moment the move out candle closes (a base and a move out candle, no departure yet)
# For each: how many candles after the move out candle closed the zone appears, how often price was already back in
# the zone before it appeared (an entry missed), and the trades: first touch after the zone appears, limit at the near
# edge, stop a tenth of the zone past the far edge, breakeven at +1R then out on a close back across the 9 EMA, target
# the nearest fresh opposing zone (else 5R); on the entry candle only its close counts in our favour.
# Usage: python lab_zone_timing.py <lab/all dir>
import sys, os, numpy as np, pandas as pd
D = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "zone_struct.py")).read()
body_src = "def zones" + src.split("\ndef zones")[1].split("\n    return out\n")[0] + "\n    return out\n"
body_src = body_src.replace("if not (l[seg].min() <= btm - span if sup else h[seg].max() >= top + span): continue", "pass")
body_src = body_src.replace("if dep < 1.5 * yard or not pause: continue", "if not pause: continue")
body_src = body_src.replace("dep_y=dep / max(yard, 1e-12), pause=pause)", "dep_y=dep / max(yard, 1e-12), pause=pause, yard=yard, ii=i)")
g = {"np": np, "os": os}; exec(body_src, g); zones = g["zones"]
SYMS = ["BTCUSD", "ETHUSD", "NQ", "US30", "USOIL", "NVDA"]
NEEDS = (1.5, 1.0, 0.5, 0.0)

def walk(o, h, l, c, e9, j, e, stop, tgt, d):
    risk = (e - stop) * d
    if risk <= 0: return None
    rt = (tgt - e) * d / risk; on = False; st = stop
    for i in range(j, len(c)):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == j: fav = (c[i] - e) * d / risk
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk
        if fav >= rt: return rt
        if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk
        if fav >= 1 and not on: on = True; st = e
    return None

for style, dep_n in (("Scalping", 20), ("Day", 8)):
    res = {nd: dict(delay=[], missed=0, n=0, R=[], Rsame=[]) for nd in NEEDS}
    for s in SYMS:
        f = os.path.join(D, f"{s}_{style}.csv")
        if not os.path.exists(f): continue
        df = pd.read_csv(f)[["t", "o", "h", "l", "c"]].dropna().reset_index(drop=True)
        if len(df) < 500: continue
        df["dt"] = pd.to_datetime(df.t, unit="s", utc=True)
        o, h, l, c = (df[k].values for k in "ohlc"); n = len(c)
        e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
        zs = zones(df, dep_bars=dep_n)
        # departure (bars after the move out candle) per zone at each need; break (close through the far edge)
        for z in zs:
            i = z["ii"]; sup = z["sup"]; z["conf"] = {}
            brk = None
            for k in range(i, min(i + 400, n)):
                if (c[k] > z["top"]) if sup else (c[k] < z["btm"]): brk = k; break
            z["brk"] = brk
            for nd in NEEDS:
                need = nd * z["yard"]; cf = None
                for k in range(i, min(i + dep_n, n)):
                    if brk is not None and k >= brk: break
                    if (l[k] <= z["btm"] - need) if sup else (h[k] >= z["top"] + need): cf = k; break
                z["conf"][nd] = cf
            # first touch after the move out candle
            tt = None
            for k in range(i + 1, min(i + 400, n)):
                if (h[k] >= z["btm"]) if sup else (l[k] <= z["top"]): tt = k; break
            z["tt"] = tt
        def target(k, e, d, risk):
            best = None
            for y in zs:
                if y["sup"] == (d == 1) and y["conf"][1.5] is not None and y["conf"][1.5] < k and (y["tt"] is None or y["tt"] >= k):
                    p = y["btm"] if d == 1 else y["top"]
                    if (p - e) * d > 0 and (best is None or (p - e) * d < (best - e) * d): best = p
            return best if best is not None else e + 5 * risk * d
        for z in zs:
            sup = z["sup"]; d = -1 if sup else 1; hg = z["top"] - z["btm"]
            near = z["btm"] if sup else z["top"]; stop = (z["top"] + 0.1 * hg) if sup else (z["btm"] - 0.1 * hg)
            for nd in NEEDS:
                cf = z["conf"][nd]
                if cf is None: continue
                r_ = res[nd]; r_["n"] += 1; r_["delay"].append(cf - z["ii"])
                # touched between the move out and the moment the zone shows: that first entry is gone
                if z["tt"] is not None and z["tt"] <= cf: r_["missed"] += 1
                # the trade: the first touch after the zone shows
                tt = None
                for k in range(cf + 1, min(cf + 400, n)):
                    if z["brk"] is not None and k > z["brk"]: break
                    if (h[k] >= near) if sup else (l[k] <= near): tt = k; break
                if tt is None: continue
                r = walk(o, h, l, c, e9, tt, near, stop, target(tt, near, d, abs(near - stop)), d)
                if r is None: continue
                r_["R"].append(r)
                if z["conf"][1.5] is not None: r_["Rsame"].append(r)
    tf = "5m" if style == "Scalping" else "1h"
    print(f"\n=== {tf} charts ===")
    print(f"{'departure':>10s} {'zones':>6s} {'on close':>9s} {'avg wait':>9s} {'missed':>7s} {'trades':>7s} {'avg R':>6s} {'win%':>5s}   {'same zones as 1.5':>18s}   {'extra zones only':>16s}")
    for nd in NEEDS:
        r_ = res[nd]; dl = np.array(r_["delay"]); R = np.array(r_["R"]); Rs = np.array(r_["Rsame"])
        extra = len(R) - len(Rs)
        # extra zones' R: total minus the ones that also pass 1.5
        ex = (R.sum() - Rs.sum()) / extra if extra else float("nan")
        print(f"{nd:10.1f} {r_['n']:6d} {np.mean(dl == 0):9.0%} {dl.mean():8.1f}c {r_['missed'] / r_['n']:7.1%} {len(R):7d} {R.mean():6.3f} {np.mean(R > 0):5.0%}   {len(Rs):6d} at {Rs.mean():6.3f}R   {extra:6d} at {ex:6.3f}R")
