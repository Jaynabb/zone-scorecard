# How long until price really moves toward the exit, and how far against us first? (Jay 2026-11-29)
# Trades: the indicator's valid setups on its exact zones, as lab_far_target.py. Each is followed for 500 candles with
# NO stop. 1R = entry to the indicator's stop (a tenth of the zone past the far edge). Target = the opposing zone, or 5R
# when that is 10R+ away (the live rule). Per trade:
#   t1 / t2 / tT   candles until price first reaches +1R / +2R / the target (na if never within 500)
#   mae_T          the furthest price went against the trade (in R) before it reached the target
#   t_stop         candles until the indicator's stop is first hit
# Usage: python lab_time_to_move.py <dir with SYMBOL_Style.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 500
GO = {"Scalping": (16, True), "Day": (14, False), "Swing": (14, False), "Longer": (14, False)}

def first(mask):
    k = np.nonzero(mask)[0]
    return k[0] if len(k) else np.nan

rows = []
for f in sorted(glob.glob(os.path.join(D, "*_*.csv"))):
    sym, style = os.path.basename(f)[:-4].split("_")
    x = pd.read_csv(f)
    o, h, l, c = (x[k].values for k in ("o", "h", "l", "c"))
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
            if proper == "TOUCH" and e_ % 2 == 1: je, e = j, (near if (o[j] - near) * d > 0 else o[j])
            elif proper == "ZONE" and e_ % 4 >= 2 and not np.isnan(g("zc")): je, e = j + 1, g("zc")
            elif proper == "EXIT" and e_ >= 4 and not np.isnan(g("x")): je, e = j + 1, g("x")
            else: continue
            if je >= len(c): continue
            risk = (e - (far - d * 0.1 * hgt)) * d
            if risk <= 0 or (tgt - e) * d <= 0: continue
            R = (tgt - e) * d / risk; RT = 5.0 if R >= 10 else R
            end = min(je + MAXB, len(c))
            fav = ((h[je:end] - e) if d == 1 else (e - l[je:end])) / risk
            adv = ((e - l[je:end]) if d == 1 else (h[je:end] - e)) / risk
            if proper == "TOUCH" and not ((c[je] > o[je]) if d == 1 else (c[je] < o[je])): fav = fav.copy(); fav[0] = max((c[je] - e) * d / risk, 0.0)
            tT = first(fav >= RT)
            rows.append(dict(sym=sym, style=style, RT=RT, risk_atr=risk / atr[j - 1],
                             t1=first(fav >= 1), t2=first(fav >= 2), tT=tT, t_stop=first(adv >= 1),
                             mae_T=adv[:int(tT) + 1].max() if not np.isnan(tT) else np.nan))
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_time_to_move.pkl"))
pd.set_option("display.width", 220)
q = lambda s: f"{s.quantile(.25):.0f} / {s.median():.0f} / {s.quantile(.75):.0f}"
out = []
for style, g in df.groupby("style"):
    hit = g.dropna(subset=["tT"])
    out.append(dict(style=style, n=len(g), reach_T=f"{len(hit) / len(g):.0%}", t_to_1R=q(g.t1.dropna()), t_to_2R=q(g.t2.dropna()), t_to_T=q(hit.tT),
                    stop_hit_first=f"{(g.t_stop < g.tT.fillna(1e9)).mean():.0%}", t_to_stop=q(g.t_stop.dropna()), stop_R_in_ATR=f"{g.risk_atr.median():.2f}"))
print("Candles (25% / median / 75%) until price reaches each level, no stop. stop_hit_first = the indicator's stop is hit before the target")
print(pd.DataFrame(out).set_index("style").to_string())
print("\nTrades that DO reach the target: how far against us first (in R of the indicator's stop), share of them")
out = []
for style, g in df.groupby("style"):
    m = g.mae_T.dropna()
    out.append(dict(style=style, n=len(m), never_past_stop=f"{(m < 1).mean():.0%}", within_1_5R=f"{(m < 1.5).mean():.0%}", within_2R=f"{(m < 2).mean():.0%}",
                    within_3R=f"{(m < 3).mean():.0%}", median_mae=f"{m.median():.2f}R", t_median=f"{g.tT.dropna().median():.0f}"))
print(pd.DataFrame(out).set_index("style").to_string())
print("\nTrades stopped out early (indicator's stop hit within N candles): share that later reach the target anyway")
out = []
for style, g in df.groupby("style"):
    r = dict(style=style)
    for n in (1, 3, 5, 10, 20):
        s = g[g.t_stop < n]
        r[f"<{n} candles"] = f"{len(s) / len(g):.0%} stopped, {s.tT.notna().mean():.0%} later hit T"
    out.append(r)
print(pd.DataFrame(out).set_index("style").to_string())
