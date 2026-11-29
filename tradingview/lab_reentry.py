# Stopped out, then the move comes anyway: does a re-entry catch it? (Jay 2026-11-29)
# Trades: the indicator's valid setups on its exact zones, as lab_far_target.py, with the live plan (stop a tenth of
# the zone past the far edge, breakeven at +1R, out on a close back across the 9 EMA, target = the opposing zone or 5R
# when it is 10R+ away). When that first trade is stopped out at a loss, a re-entry is armed:
#   trigger  a candle closes back past the zone's near edge (above demand, below supply) within W candles of the stop
#   entry    at that close; stop a tenth of the zone past the extreme price reached since the first entry (the sweep)
#   cancel   price closes past the first target first, or the re-entry stop would be more than K times the first risk
#   exit     the live plan again, same target price
# Re-entries are sized to the same dollar risk as the first trade, so a setup with a re-entry risks 2R in total.
# Shown: R per setup (first trade + re-entry), per re-entry, and how often the re-entry fires.
# Usage: python lab_reentry.py <dir with SYMBOL_Style.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 500
GO = {"Scalping": (16, True), "Day": (14, False), "Swing": (14, False), "Longer": (14, False)}
RULES = [(10, 3), (20, 3), (50, 3), (20, 2), (20, 5)]

def walk(o, h, l, c, e9, je, e, d, stop, tgt, fo):
    risk = (e - stop) * d; rt = (tgt - e) * d / risk; on = False; st = stop
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == je and fo is not None: fav = fo / risk
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk, i
        if fav >= rt: return rt, i
        if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk, i
        if fav >= 1 and not on: on = True; st = e
    return (c[end - 1] - e) * d / risk, end - 1

rows = []
for f in sorted(glob.glob(os.path.join(D, "*_*.csv"))):
    sym, style = os.path.basename(f)[:-4].split("_")
    x = pd.read_csv(f)
    o, h, l, c = (x[k].values for k in ("o", "h", "l", "c"))
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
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
            stop = far - d * 0.1 * hgt; risk = (e - stop) * d
            if risk <= 0 or (tgt - e) * d <= 0: continue
            tp = e + d * 5 * risk if (tgt - e) * d / risk >= 10 else tgt
            r1, xi = walk(o, h, l, c, e9, je, e, d, stop, tp, fo)
            r = dict(sym=sym, style=style, first=r1)
            for W, K in RULES:
                rr = np.nan
                if r1 <= -0.99:
                    ext = l[je:xi + 1].min() if d == 1 else h[je:xi + 1].max()
                    for i in range(xi + 1, min(xi + 1 + W, len(c) - 1)):
                        ext = min(ext, l[i]) if d == 1 else max(ext, h[i])
                        if (c[i] - tp) * d >= 0: break
                        if (c[i] - near) * d > 0:
                            s2 = ext - d * 0.1 * hgt; r2 = (c[i] - s2) * d
                            if r2 > 0 and r2 <= K * risk and (tp - c[i]) * d > 0:
                                rr, _ = walk(o, h, l, c, e9, i + 1, c[i], d, s2, tp, None)
                            break
                r[f"re_W{W}_K{K}"] = rr
            rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_reentry.pkl"))
pd.set_option("display.width", 220)
out = []
for style, g2 in df.groupby("style"):
    row = dict(style=style, n=len(g2), stopped=f"{(g2['first'] <= -0.99).mean():.0%}", per_setup_now=round(g2["first"].mean(), 3))
    for W, K in RULES:
        k = f"re_W{W}_K{K}"; re = g2[k].dropna()
        row[f"W{W} K{K}"] = f"{(g2['first'] + g2[k].fillna(0)).mean():+.3f} ({len(re) / len(g2):.0%} fire, {re.mean():+.2f}R, win {(re > 0).mean():.0%})"
    out.append(row)
print("R per setup: now (first trade only) vs with a re-entry. W = candles after the stop to get back in, K = max re-entry risk as a multiple of the first")
print("cells: R per setup (share of setups with a re-entry, mean R per re-entry, re-entry win rate)")
print(pd.DataFrame(out).set_index("style").T.to_string())
print("\nScalping by symbol, W20 K3: R per re-entry (n)")
sc = df[df.style == "Scalping"]
print(sc.groupby("sym")["re_W20_K3"].agg(["mean", "count"]).round(2))
print("\nAll styles by symbol, W20 K3: R per re-entry (n)")
print(df.groupby("sym")["re_W20_K3"].agg(["mean", "count"]).round(2))
