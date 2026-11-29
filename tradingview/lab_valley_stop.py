# Stop under the first valley outside the zone (Jay 2026-11-29): after a demand entry, the first pullback low that forms
# above the zone (a dip into the 9 EMA on his 5m BTC chart) becomes the new stop; mirror for supply (first peak below
# the zone). Trades: the indicator's valid setups on its exact zones, as lab_far_target.py (proper entry type, GO score,
# One And Done on Scalping). First stop a tenth of the zone past the far edge; 1R = entry to that stop. Target = the
# indicator's (opposing zone), replaced by 5R when it is 10R or more away (the live TP rule).
# Valley = a candle whose low is the lowest of the 2 candles each side (known 2 candles later), entirely above the zone's
# near edge, after the entry. Peaks mirror it. Stop rules:
#   BASE     the live plan: breakeven at +1R, then out on a close back across the 9 EMA (target / 5R as the cap)
#   FIXED    no stop moves, target / 5R only
#   V1       stop to just under the first valley (a tenth of the zone below its low), never lower than the first stop
#   V1_EMA   V1, counting only a valley whose candle touched the 9 EMA (Jay's arrows)
#   VTRAIL   V1, then up to each new higher valley
#   V1+BASE  V1 plus the live plan's breakeven and 9 EMA exit
#   E200     the live plan with the first stop at the 200 EMA (chart candles) when it sits beyond the zone's far edge at the
#            entry; trades where it does not are left out of E200 and of E200_ref (the same trades with the normal stop).
#            The target stays at the same price; R is measured on each version's own risk
# A candle hitting stop and target counts as the stop; open after 500 candles = closed there.
# Usage: python lab_valley_stop.py <dir with SYMBOL_Style.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 500; P = 2
GO = {"Scalping": (16, True), "Day": (14, False), "Swing": (14, False), "Longer": (14, False)}

def walk(o, h, l, c, e9, je, e, d, risk, tgt, fo, near, hgt, mode):
    stop = e - d * risk; rt = (tgt - e) * d / risk; on = False; moved = False
    ext = l if d == 1 else h
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == je and fo is not None: fav = fo / risk
        if (l[i] <= stop) if d == 1 else (h[i] >= stop): return (stop - e) * d / risk
        if fav >= rt: return rt
        if mode in ("BASE", "V1+BASE"):
            if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk
            if fav >= 1 and not on: on = True; stop = e if (e - stop) * d > 0 else stop
        if mode.startswith("V") and not (moved and mode != "VTRAIL"):
            k = i - P                       # the candle P back is a confirmed valley once the P candles after it are in
            if k - P > je:
                win = ext[k - P:k + P + 1]
                is_v = ext[k] == (win.min() if d == 1 else win.max())
                outside = (l[k] > near) if d == 1 else (h[k] < near)
                touch = (l[k] <= e9[k]) if d == 1 else (h[k] >= e9[k])
                if is_v and outside and (mode != "V1_EMA" or touch):
                    ns = ext[k] - d * 0.1 * hgt
                    if (ns - stop) * d > 0: stop = ns
                    moved = True
    return (c[end - 1] - e) * d / risk

MODES = ["BASE", "FIXED", "V1", "V1_EMA", "VTRAIL", "V1+BASE"]
rows = []
for f in sorted(glob.glob(os.path.join(D, "*_*.csv"))):
    sym, style = os.path.basename(f)[:-4].split("_")
    x = pd.read_csv(f)
    o, h, l, c = (x[k].values for k in ("o", "h", "l", "c"))
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    e200 = pd.Series(c).ewm(span=200, adjust=False).mean().values
    go_min, need_ema = GO[style]
    for side in ("s", "d"):
        sup = side == "s"; d = -1 if sup else 1
        ev = x[side + "_ev"].values
        for j in np.nonzero(~np.isnan(ev))[0]:
            g = lambda k: x[f"{side}_{k}"].values[j]
            e_, top, btm = int(ev[j]), g("top"), g("btm"); hgt = top - btm
            if not hgt > 0: continue
            near = btm if sup else top; far = top if sup else btm
            pur, trend, ema, tgt, fl, vis = int(g("pur")), int(g("trend")), int(g("ema")), g("tgt"), int(g("flags")), int(g("vis"))
            if np.isnan(tgt) or fl & 7 or (style == "Scalping" and vis != 1): continue
            rrr = (tgt - near) * d / hgt
            total = int(g("score")) + pur + (4 if rrr >= 5 else 2 if rrr >= 3 else 0)
            if total < go_min or (need_ema and ema != 1): continue
            proper = "TOUCH" if pur == 4 else "ZONE" if pur == 2 and trend == 4 else "EXIT"
            if proper == "TOUCH" and e_ % 2 == 1:
                e = near if (o[j] - near) * d > 0 else o[j]
                fo = None if ((c[j] > o[j]) if d == 1 else (c[j] < o[j])) else max((c[j] - e) * d, 0.0)
                je = j
            elif proper == "ZONE" and e_ % 4 >= 2 and not np.isnan(g("zc")): je, e, fo = j + 1, g("zc"), None
            elif proper == "EXIT" and e_ >= 4 and not np.isnan(g("x")): je, e, fo = j + 1, g("x"), None
            else: continue
            if je >= len(c): continue
            risk = (e - (far - d * 0.1 * hgt)) * d
            if risk <= 0 or (tgt - e) * d <= 0: continue
            R = (tgt - e) * d / risk
            tp = e + d * 5 * risk if R >= 10 else tgt
            r = dict(sym=sym, style=style, side=side)
            for m in MODES: r[m] = walk(o, h, l, c, e9, je, e, d, risk, tp, fo, near, hgt, m)
            ea = e200[je - 1]
            if (far - ea) * d > 0:
                r2 = (e - ea) * d
                r["E200"] = walk(o, h, l, c, e9, je, e, d, r2, tp, fo, near, hgt, "BASE")
                r["E200_ref"] = r["BASE"]; r["E200_x"] = r2 / risk
            rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_valley_stop.pkl"))
pd.set_option("display.width", 220)
print("mean R per trade by style (n)")
print(df.groupby("style")[MODES].mean().round(3).assign(n=df.groupby("style").size()))
print("\nStop at the 200 EMA (when beyond the zone): mean R, same trades with the normal stop, how many times wider the stop is")
e2 = df.dropna(subset=["E200"])
print(e2.groupby("style")[["E200", "E200_ref", "E200_x"]].mean().round(3).assign(n=e2.groupby("style").size(), of_all=df.groupby("style").size()))
print("\nwin rate (R > 0) by style")
print(df.groupby("style")[MODES].apply(lambda g: (g > 0).mean()).round(2))
print("\nScalping by symbol, mean R")
sc = df[df.style == "Scalping"]
print(sc.groupby("sym")[MODES].mean().round(2).assign(n=sc.groupby("sym").size()))
print("\nAll styles by symbol, mean R")
print(df.groupby("sym")[MODES].mean().round(2).assign(n=df.groupby("sym").size()))
