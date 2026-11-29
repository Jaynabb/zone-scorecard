# Thin zones mean thin stops: does a wider stop survive the first pullback and pay more? (Jay 2026-11-29)
# Trades: the indicator's valid setups on its exact zones, as lab_far_target.py. Exit = the live plan: breakeven at
# +1R, out on a close back across the 9 EMA, target = the opposing zone (5R of the normal stop when it is 10R+ away),
# the target price is the same for every stop. R is measured on each stop's own risk, so a wider stop means a smaller
# position for the same dollar risk and the rows compare money made per dollar risked. Stops past the far edge:
#   Z0.1   a tenth of the zone height (the indicator's)          Z0.5 / Z1   half / one zone height
#   A0.5   half an ATR(14) of the chart candles                  A1          one ATR
#   MIN1A  the normal stop, but never closer than 1 ATR to the entry
#   CLOSE  out only when a candle closes past the far edge, with a hard stop 1 ATR past it (risk = the hard stop)
# "instant" = stopped out within the first 3 candles. A candle hitting stop and target counts as the stop.
# Usage: python lab_stop_width.py <dir with SYMBOL_Style.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 500
GO = {"Scalping": (16, True), "Day": (14, False), "Swing": (14, False), "Longer": (14, False)}
VARS = ["Z0.1", "Z0.5", "Z1", "A0.5", "A1", "MIN1A", "CLOSE"]

def walk(o, h, l, c, e9, je, e, d, stop, tgt, fo, close_lvl=None):
    risk = (e - stop) * d; rt = (tgt - e) * d / risk; on = False; st = stop
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == je and fo is not None: fav = fo / risk
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk, i - je
        if close_lvl is not None and not on and ((c[i] < close_lvl) if d == 1 else (c[i] > close_lvl)): return (c[i] - e) * d / risk, i - je
        if fav >= rt: return rt, i - je
        if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk, i - je
        if fav >= 1 and not on: on = True; st = e
    return (c[end - 1] - e) * d / risk, end - 1 - je

rows = []
for f in sorted(glob.glob(os.path.join(D, "*_*.csv"))):
    sym, style = os.path.basename(f)[:-4].split("_")
    x = pd.read_csv(f)
    o, h, l, c = (x[k].values for k in ("o", "h", "l", "c"))
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
    atr = pd.Series(tr).ewm(alpha=1 / 14, adjust=False).mean().values
    go_min, need_ema = GO[style]
    for side in ("s", "d"):
        sup = side == "s"; d = -1 if sup else 1
        ev = x[side + "_ev"].values
        for j in np.nonzero(~np.isnan(ev))[0]:
            g = lambda k: x[f"{side}_{k}"].values[j]
            e_, top, btm = int(ev[j]), g("top"), g("btm"); hgt = top - btm
            if not hgt > 0 or j < 15: continue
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
            a = atr[j - 1]
            base = far - d * 0.1 * hgt; risk = (e - base) * d
            if risk <= 0 or (tgt - e) * d <= 0: continue
            tp = e + d * 5 * risk if (tgt - e) * d / risk >= 10 else tgt
            stops = {"Z0.1": base, "Z0.5": far - d * 0.5 * hgt, "Z1": far - d * hgt, "A0.5": far - d * 0.5 * a, "A1": far - d * a,
                     "MIN1A": base if (e - base) * d >= a else e - d * a}
            r = dict(sym=sym, style=style, hgt_atr=hgt / a)
            for k, sp in stops.items():
                r[k], r["n_" + k] = walk(o, h, l, c, e9, je, e, d, sp, tp, fo)
            r["CLOSE"], r["n_CLOSE"] = walk(o, h, l, c, e9, je, e, d, far - d * a, tp, fo, close_lvl=far)
            rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_stop_width.pkl"))
pd.set_option("display.width", 220)
print("mean R per trade (per dollar risked) by style (n)")
print(df.groupby("style")[VARS].mean().round(3).assign(n=df.groupby("style").size()))
print("\nstopped out within 3 candles (share of trades)")
print(df.groupby("style").apply(lambda g: pd.Series({v: ((g[v] < 0) & (g["n_" + v] < 3)).mean() for v in VARS})).round(2))
print("\nwin rate (R > 0)")
print(df.groupby("style")[VARS].apply(lambda g: (g > 0).mean()).round(2))
df["thin"] = pd.cut(df.hgt_atr, [0, 0.5, 1, 2, 1e9], labels=["<0.5 ATR", "0.5-1 ATR", "1-2 ATR", "2+ ATR"])
print("\nScalping by zone height (in ATRs): mean R")
sc = df[df.style == "Scalping"]
print(sc.groupby("thin", observed=True)[VARS].mean().round(2).assign(n=sc.groupby("thin", observed=True).size()))
print("\nAll styles by zone height (in ATRs): mean R")
print(df.groupby("thin", observed=True)[VARS].mean().round(2).assign(n=df.groupby("thin", observed=True).size()))
print("\nScalping by symbol: mean R")
print(sc.groupby("sym")[VARS].mean().round(2).assign(n=sc.groupby("sym").size()))
