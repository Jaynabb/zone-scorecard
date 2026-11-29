# Catching more zones, sooner (Jay 2026-11-29: a base on BTC 5m that left by grinding up was never drawn). Zones as
# scored_entry_backtest.py (one impulse candle at least the typical body, every base candle at most half its body,
# departure of one zone height within 8 candles), against two additions:
#   SLOW    the impulse may be a run of 2 or 3 candles in the same direction (each closing beyond the one before);
#           their combined body is the impulse, the base before them is held to half of it. Only zones the normal
#           finder does not already have (no overlap with a normal zone of the same side and base time)
#   FORMING the normal zones, but tradable from the candle after the impulse instead of after the departure: the
#           trades taken on a touch before the zone has departed (including bases that never depart)
# Every first touch: score as scored_entry_backtest.py (valid at the GO line, 9 EMA agreeing on Scalping), limit at
# the near edge, stop a tenth of the zone past the far edge, live exit plan (breakeven at +1R, out on a close back
# across the 9 EMA, target = nearest unbroken opposing zone, 5R when it is 10R+ away or missing).
# Usage: python zone_speed_backtest.py <datadir with SYMBOL_5m/1h/1d.csv>
import sys, numpy as np, pandas as pd
DATA = sys.argv[1]
base = open(__file__.replace("zone_speed_backtest.py", "scored_entry_backtest.py")).read()
g = {"__name__": "lib"}; sys.argv = [sys.argv[0], DATA]
exec(base.split("for style, lo, mid, hi, go_min, need_ema in STYLES:")[0], g)
load, zones, broken_at, score, first_touch = (g[x] for x in ("load", "zones", "broken_at", "score", "first_touch"))
mid_trend, high_range, SYMS, STYLES, MAXB = g["mid_trend"], g["high_range"], g["SYMS"], g["STYLES"], g["MAXB"]

def slow_zones(o, h, l, c, yard):
    out = []; body = np.abs(c - o)
    for i in range(25, len(c) - 8):
        for m in (2, 3):
            s0 = i - m + 1
            up = c[i] > o[i]
            run = all((c[k] > o[k]) == up for k in range(s0, i + 1)) and all((c[k] > c[k - 1]) if up else (c[k] < c[k - 1]) for k in range(s0 + 1, i + 1))
            imp = abs(c[i] - o[s0])
            if not run or not yard[i] > 0 or imp < yard[i]: continue
            n = 0; j = s0 - 1
            while j >= 0 and n < 4 and body[j] <= 0.5 * imp: n += 1; j -= 1
            if n == 0: continue
            b0, b1 = s0 - n, s0 - 1
            if up: btm = l[b0:b1 + 1].min(); top = np.maximum(o, c)[b0:b1 + 1].max()
            else: top = h[b0:b1 + 1].max(); btm = np.minimum(o, c)[b0:b1 + 1].min()
            hgt = top - btm
            if hgt <= 0 or hgt > 4 * yard[i]: continue
            k_end = min(i + 8, len(c) - 1)
            hit = [k for k in range(i, k_end + 1) if (h[k] >= top + hgt if up else l[k] <= btm - hgt)]
            if not hit: continue
            out.append(dict(k=hit[0], sup=not up, top=top, btm=btm, i=i, n=n, b0=b0)); break
    return out

def forming_zones(o, h, l, c, yard):
    # the normal finder without the departure: known from the impulse candle's close
    out = []; body = np.abs(c - o)
    for i in range(25, len(c) - 8):
        imp = body[i]
        if not yard[i] > 0 or imp < yard[i]: continue
        up = c[i] > o[i]; n = 0; j = i - 1
        while j >= 0 and n < 4 and body[j] <= 0.5 * imp: n += 1; j -= 1
        if n == 0: continue
        b0, b1 = i - n, i - 1
        if up: btm = l[b0:b1 + 1].min(); top = np.maximum(o, c)[b0:b1 + 1].max()
        else: top = h[b0:b1 + 1].max(); btm = np.minimum(o, c)[b0:b1 + 1].min()
        hgt = top - btm
        if hgt <= 0 or hgt > 4 * yard[i]: continue
        k_end = min(i + 8, len(c) - 1)
        hit = [k for k in range(i, k_end + 1) if (h[k] >= top + hgt if up else l[k] <= btm - hgt)]
        out.append(dict(k=i, dep=hit[0] if hit else None, sup=not up, top=top, btm=btm, i=i, n=n))
    return out

def walk(o, h, l, c, e9, j, e, d, stop, tgt):
    risk = (e - stop) * d; rt = (tgt - e) * d / risk; on = False; st = stop
    end = min(j + MAXB, len(c))
    for i in range(j, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == j and not ((c[i] > o[i]) if d == 1 else (c[i] < o[i])): fav = max((c[i] - e) * d / risk, 0.0)
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk
        if fav >= rt: return rt
        if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk
        if fav >= 1 and not on: on = True; st = e
    return (c[end - 1] - e) * d / risk

rows = []
for style, lo, mid, hi, go_min, need_ema in STYLES:
    for s in SYMS:
        L, M, H = load(s, lo), load(s, mid), load(s, hi)
        if len(L) < 300 or len(M) < 60 or len(H) < 25: continue
        o, h, l, c = [L[x].values for x in ("Open", "High", "Low", "Close")]; t = L.index
        trend = mid_trend(t, M); rT, rB = high_range(t, H)
        e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
        sig = np.where(c > e9, 1, np.where(c < e9, -1, 0))
        yl = pd.Series(np.abs(c - o)).rolling(20).median().values
        norm = zones(o, h, l, c, yl)
        for z in norm: z["brk"] = broken_at(z, c, z["k"] + 1)
        slow = [z for z in slow_zones(o, h, l, c, yl) if not any(nz["sup"] == z["sup"] and nz["top"] >= z["btm"] and nz["btm"] <= z["top"] and abs(nz["i"] - z["i"]) <= 6 for nz in norm)]
        for z in slow: z["brk"] = broken_at(z, c, z["k"] + 1)
        form = forming_zones(o, h, l, c, yl)
        for z in form: z["brk"] = broken_at(z, c, z["k"] + 1)
        allz = norm + slow          # opposing zones for scoring / targets: everything the finder would draw
        def trade(z, j, kind):
            if j is None or j < 1: return
            d = -1 if z["sup"] else 1
            if need_ema and sig[j - 1] != d: return
            rng = (None, None) if np.isnan(rT[j - 1]) else (rT[j - 1], rB[j - 1])
            total, s_tr, opp = score(z, allz, None, j, j, (h, l, c), trend[j - 1], rng)
            if total < go_min: return
            hgt = z["top"] - z["btm"]; near = z["btm"] if z["sup"] else z["top"]; far = z["top"] if z["sup"] else z["btm"]
            e = near if (o[j] - near) * d > 0 else o[j]; stop = far - d * 0.1 * hgt; risk = (e - stop) * d
            if risk <= 0: return
            R = None if opp is None else (opp - e) * d / risk
            tp = e + d * 5 * risk if R is None or R >= 10 or R <= 0 else opp
            rows.append(dict(style=style, sym=s, kind=kind, R=walk(o, h, l, c, e9, j, e, d, stop, tp)))
        for z in norm: trade(z, first_touch(z, o, h, l, c, z["k"] + 1), "NORMAL")
        for z in slow: trade(z, first_touch(z, o, h, l, c, z["k"] + 1), "SLOW")
        for z in form:
            j = first_touch(z, o, h, l, c, z["i"] + 1)
            if j is not None and (z["dep"] is None or j <= z["dep"]): trade(z, j, "FORMING")
    print(style, "done", flush=True)
df = pd.DataFrame(rows); df.to_pickle(DATA.rstrip("/") + "/zone_speed_backtest.pkl")
pd.set_option("display.width", 200)
print("\nmean R per trade (trades)")
print(df.groupby(["style", "kind"]).R.agg(lambda r: f"{r.mean():+.3f} ({len(r)})").unstack().to_string())
print("\nwin rate")
print(df.groupby(["style", "kind"]).R.apply(lambda r: f"{(r > 0).mean():.0%}").unstack().to_string())
print("\nby symbol, mean R")
print(df.groupby(["style", "sym", "kind"]).R.agg(lambda r: f"{r.mean():+.2f} ({len(r)})").unstack().to_string())
