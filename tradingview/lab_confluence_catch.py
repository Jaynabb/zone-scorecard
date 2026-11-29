# Catching the moves the tight stop leaves on the table with 9 EMA, 200 EMA and VWAP confluence (Jay 2026-11-29).
# Trades: the indicator's valid setups on its exact zones (as lab_far_target.py), Scalping and Day (the styles with
# volume for VWAP; Yahoo 5m / 1h volume on the export's prices, session VWAP and bands as lab_vwap_confluence.py).
# Live plan for every trade: stop a tenth of the zone past the far edge, breakeven at +1R, out on a close back across
# the 9 EMA, target = the opposing zone or 5R when it is 10R+ away. Confluence, read on the candle before the entry:
#   E9    the close is on the trade's side of the 9 EMA (above for demand)
#   E200  the close is on the trade's side of the 200 EMA (with the trend)
#   VW    the price is within 1 band of VWAP or past it on the trade's side (not stretched; band units signed with the trade)
# Part 1, first entries: R per trade split by each confluence.
# Part 2, re-entries after the first trade is stopped out, within 20 candles, sized to the same dollar risk, stop a
# tenth of the zone past the extreme since the first entry (at most 5x the first risk), same target and plan:
#   ZONE   trigger = a close back past the zone's near edge             EMA9   trigger = a close back across the 9 EMA
#   each alone, and with E200, VW and both at the trigger candle.
# Usage: python lab_confluence_catch.py <lab dir with SYMBOL_Style.csv> <dir with SYMBOL_5m.csv / SYMBOL_1h.csv>
import sys, glob, os, numpy as np, pandas as pd
D, V = sys.argv[1], sys.argv[2]; MAXB = 500; W = 20; K = 5
GO = {"Scalping": (16, True), "Day": (14, False)}
src = open(__file__.replace("lab_confluence_catch.py", "lab_vwap_confluence.py")).read()
g0 = {"np": np, "pd": pd, "os": os, "V": V, "VTF": {"Scalping": "5m", "Day": "1h"}}
exec("def vwap_bands" + src.split("\ndef vwap_bands")[1].split("\nrows = []")[0], g0); vwap_bands = g0["vwap_bands"]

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

TRIG = ["ZONE", "EMA9"]; CONF = ["any", "E200", "VW", "E200+VW"]
rows = []
for style in GO:
    for f in sorted(glob.glob(os.path.join(D, f"*_{style}.csv"))):
        sym = os.path.basename(f).split("_")[0]
        x = pd.read_csv(f); o, h, l, c = (x[k].values for k in ("o", "h", "l", "c"))
        vw, vsd = vwap_bands(x, sym, style)
        e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
        e200 = pd.Series(c).ewm(span=200, adjust=False).mean().values
        go_min, need_ema = GO[style]
        for side in ("s", "d"):
            sup = side == "s"; d = -1 if sup else 1
            ev = x[side + "_ev"].values
            conf = lambda i: dict(E9=bool((c[i] - e9[i]) * d > 0), E200=bool((c[i] - e200[i]) * d > 0),
                                  VW=np.nan if np.isnan(vw[i]) or np.isnan(vsd[i]) else bool((c[i] - vw[i]) / vsd[i] * d >= -1))
            for j in np.nonzero(~np.isnan(ev))[0]:
                g = lambda k: x[f"{side}_{k}"].values[j]
                e_, top, btm = int(ev[j]), g("top"), g("btm"); hgt = top - btm
                if not hgt > 0 or j < 201: continue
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
                r = dict(sym=sym, style=style, first=r1, **conf(je - 1))
                for tg in TRIG:
                    for cf in CONF:
                        rr = np.nan
                        if r1 <= -0.99:
                            ext = l[je:xi + 1].min() if d == 1 else h[je:xi + 1].max()
                            for i in range(xi + 1, min(xi + 1 + W, len(c) - 1)):
                                ext = min(ext, l[i]) if d == 1 else max(ext, h[i])
                                if (c[i] - tp) * d >= 0: break
                                lvl = near if tg == "ZONE" else e9[i]
                                if (c[i] - lvl) * d <= 0: continue
                                k = conf(i)
                                ok = (cf == "any" or (cf == "E200" and k["E200"]) or (cf == "VW" and k["VW"] is True)
                                      or (cf == "E200+VW" and k["E200"] and k["VW"] is True))
                                if not ok: continue
                                s2 = ext - d * 0.1 * hgt; r2 = (c[i] - s2) * d
                                if 0 < r2 <= K * risk and (tp - c[i]) * d > 0:
                                    rr, _ = walk(o, h, l, c, e9, i + 1, c[i], d, s2, tp, None)
                                break
                        r[f"{tg}|{cf}"] = rr
                rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_confluence_catch.pkl"))
pd.set_option("display.width", 220)
print("Part 1, first entries: mean R (n) with / without each confluence at entry")
out = []
for style, g2 in df.groupby("style"):
    row = dict(style=style, all=f"{g2['first'].mean():+.3f} ({len(g2)})")
    for k in ("E9", "E200", "VW"):
        gg = g2.dropna(subset=[k])
        for v in (True, False):
            s = gg[gg[k] == v]["first"]; row[f"{k} {'yes' if v else 'no'}"] = f"{s.mean():+.3f} ({len(s)})"
    s = g2[(g2.E200 == True) & (g2.VW == True)]["first"]; row["E200+VW"] = f"{s.mean():+.3f} ({len(s)})"
    out.append(row)
print(pd.DataFrame(out).set_index("style").T.to_string())
print("\nPart 2, re-entries after a stop-out: R per setup (share of setups that re-enter, mean R per re-entry, re-entry win rate)")
out = []
for style, g2 in df.groupby("style"):
    row = dict(style=style, now=f"{g2['first'].mean():+.3f}")
    for tg in TRIG:
        for cf in CONF:
            k = f"{tg}|{cf}"; re = g2[k].dropna()
            row[k] = f"{(g2['first'] + g2[k].fillna(0)).mean():+.3f} ({len(re) / len(g2):.0%}, {re.mean():+.2f}R, win {(re > 0).mean():.0%})"
    out.append(row)
print(pd.DataFrame(out).set_index("style").T.to_string())
print("\nPart 2 by symbol, mean R per re-entry (n)")
cols = [f"{tg}|{cf}" for tg in TRIG for cf in CONF]
print(df.groupby(["style", "sym"])[cols].agg(lambda s: f"{s.mean():+.2f} ({s.count()})").to_string())
