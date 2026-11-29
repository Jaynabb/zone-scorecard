# How to exit when the target zone is far away (Jay 2026-11-29: a 43:1 zone to zone trade is a stretch).
# Trades: the indicator's valid setups on its exact zones (jay_sd_lab.pine exports, see make_lab.py / lab_backtest.py):
# proper entry type, score at the GO line (16 + EMA agreement on Scalping, 14 elsewhere), never a reaction, retired or
# superseded zone, first visit only on Scalping (One And Done). Stop a tenth of the zone past the far edge.
# Target distance in R = (target - entry) / risk, target = the indicator's (nearest opposing entry timeframe zone, else
# Mid, else High). Exits compared, all with the same stop:
#   TGT     hold to the target zone
#   2R/3R/5R fixed, or the target when it is nearer
#   EMA9    the indicator's 9 EMA exit: breakeven at +1R, out on a close back across the 9 EMA, target as the cap
#   EMA9_5R the 9 EMA exit with 5R as the cap
#   EMA200 / EMA200_5R  the 9 EMA exit with the 200 EMA instead (breakeven at +1R, out on a close back across the 200
#           EMA), the target zone / 5R as the cap
#   FLIP200 / FLIP200_5R  the Super Secret 200 EMA colour flip: out on the first close back across the 200 EMA after one
#           on the trade's side, no breakeven step, the target / 5R as the cap
#   HALF    half off at 2R (stop to breakeven), the rest on the 9 EMA exit
#   PAST    a zone from the past (entry timeframe zone already visited, still alive) 5 to 10R away as the exit, else 5R
#   PAST_any the nearest zone from the past 1 to 10R away, else 5R
#   PDHL    the previous day's high (longs) or low (shorts) when it is at least 1R away, else 2R; target if nearer
# A candle hitting stop and target counts as the stop; open after 500 candles = closed there.
# Usage: python lab_far_target.py <dir with SYMBOL_Style.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 500
GO = {"Scalping": (16, True), "Day": (14, False), "Swing": (14, False), "Longer": (14, False)}

def walk(h, l, c, je, e, d, risk, tgt, fo, e9=None, half=False):
    st, on, booked, w = -1.0, False, 0.0, 1.0
    rt = (tgt - e) * d / risk
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == je and fo is not None: fav = fo / risk
        adv = ((l[i] - e) if d == 1 else (e - h[i])) / risk
        if adv <= st: return booked + w * st
        if fav >= rt: return booked + w * rt
        if half and w == 1.0 and fav >= 2: booked, w, st = 1.0, 0.5, 0.0
        if e9 is not None and on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])):
            return booked + w * (c[i] - e) * d / risk
        if fav >= 1: on = True; st = max(st, 0.0)
    return booked + w * (c[end - 1] - e) * d / risk

def flip(h, l, c, je, e, d, risk, tgt, fo, em):
    # the 200 EMA colour flip exit: out on the first close on the wrong side of the EMA after a close on the trade's
    # side (green to red for a buy), from the entry on, no breakeven step; original stop, the target as the cap
    rt = (tgt - e) * d / risk; ok = False
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == je and fo is not None: fav = fo / risk
        adv = ((l[i] - e) if d == 1 else (e - h[i])) / risk
        if adv <= -1: return -1.0
        if fav >= rt: return rt
        side = (c[i] - em[i]) * d > 0
        if ok and not side: return (c[i] - e) * d / risk
        ok = ok or side
    return (c[end - 1] - e) * d / risk

rows = []
for f in sorted(glob.glob(os.path.join(D, "*_*.csv"))):
    sym, style = os.path.basename(f)[:-4].split("_")
    x = pd.read_csv(f)
    o, h, l, c, t = (x[k].values for k in ("o", "h", "l", "c", "t"))
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    e200 = pd.Series(c).ewm(span=200, adjust=False).mean().values
    day = (t // 86400).astype(int)
    dd = pd.DataFrame({"day": day, "h": h, "l": l}).groupby("day").agg(h=("h", "max"), l=("l", "min"))
    pdh = pd.Series(day).map(dd.h.shift(1)).values; pdl = pd.Series(day).map(dd.l.shift(1)).values
    go_min, need_ema = GO[style]
    # zones from the past: every entry timeframe zone already visited, near edge, first visit bar, and the bar a candle
    # closes through its far edge (as lab_counter_trend.py)
    used = {}
    for sd in ("s", "d"):
        zs = {}
        for j in np.nonzero(~np.isnan(x[sd + "_ev"].values))[0]:
            zs.setdefault((x[sd + "_top"].values[j], x[sd + "_btm"].values[j]), j)
        lst = []
        for (zt, zb), j0 in zs.items():
            dead = np.nonzero((c[j0:] > zt) if sd == "s" else (c[j0:] < zb))[0]
            lst.append((zb if sd == "s" else zt, j0, j0 + dead[0] if len(dead) else len(c)))
        used[sd] = lst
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
            near_t = lambda m: e + d * min(m, R) * risk
            r = dict(sym=sym, style=style, side=side, R=R)
            r["TGT"] = walk(h, l, c, je, e, d, risk, tgt, fo)
            for m in (2, 3, 5): r[f"{m}R"] = walk(h, l, c, je, e, d, risk, near_t(m), fo)
            r["EMA9"] = walk(h, l, c, je, e, d, risk, tgt, fo, e9)
            r["EMA9_5R"] = walk(h, l, c, je, e, d, risk, near_t(5), fo, e9)
            r["EMA200"] = walk(h, l, c, je, e, d, risk, tgt, fo, e200)
            r["EMA200_5R"] = walk(h, l, c, je, e, d, risk, near_t(5), fo, e200)
            r["FLIP200"] = flip(h, l, c, je, e, d, risk, tgt, fo, e200)
            r["FLIP200_5R"] = flip(h, l, c, je, e, d, risk, near_t(5), fo, e200)
            r["HALF"] = walk(h, l, c, je, e, d, risk, tgt, fo, e9, half=True)
            p = pdh[je] if d == 1 else pdl[je]
            pr = (p - e) * d / risk if not np.isnan(p) else np.nan
            r["PDHL"] = walk(h, l, c, je, e, d, risk, near_t(pr if pr >= 1 else 2), fo)
            # nearest zone from the past on the way to the target (opposing side, alive, 1R or more away)
            ups = sorted(u for u in ((ne - e) * d / risk for ne, j0, jd in used["d" if sup else "s"] if j0 < je <= jd) if 1 <= u < R)
            r["U"] = ups[0] if ups else np.nan
            u510 = next((u for u in ups if 5 <= u <= 10), np.nan)
            r["PAST"] = walk(h, l, c, je, e, d, risk, near_t(u510 if not np.isnan(u510) else 5), fo)
            r["PAST_any"] = walk(h, l, c, je, e, d, risk, near_t(ups[0] if ups and ups[0] <= 10 else 5), fo)
            rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_far_target.pkl"))
EX = ["TGT", "2R", "3R", "5R", "EMA9", "EMA9_5R", "EMA200", "EMA200_5R", "FLIP200", "FLIP200_5R", "HALF", "PDHL"]
df["bucket"] = pd.cut(df.R, [0, 3, 5, 10, 20, 1e9], labels=["<3R", "3-5R", "5-10R", "10-20R", "20R+"])
pd.set_option("display.width", 200)
for style, g in df.groupby("style"):
    print(f"\n{style}: mean R per trade by target distance (n)")
    t = g.groupby("bucket", observed=True)[EX].mean().round(2); t.insert(0, "n", g.groupby("bucket", observed=True).size())
    print(t)
print("\nAll styles, target 10R or more, mean R by symbol")
far = df[df.R >= 10]
print(far.groupby("sym")[EX].mean().round(2).assign(n=far.groupby("sym").size()))
print("\nTarget 10R or more, mean R by style")
print(far.groupby("style")[EX].mean().round(2).assign(n=far.groupby("style").size()))
print("\nScalping, target 10R or more, mean R by symbol")
fs = far[far.style == "Scalping"]
print(fs.groupby("sym")[EX].mean().round(2).assign(n=fs.groupby("sym").size()))
print("\nTarget 10R or more with a zone from the past 5 to 10R away: exit there (PAST) vs 5R vs holding (n)")
fh = far.assign(has_past=far.U.between(5, 10))
print(fh.groupby(["style", "has_past"])[["TGT", "5R", "PAST", "PAST_any", "EMA9"]].mean().round(2).assign(n=fh.groupby(["style", "has_past"]).size()))
print("\nTarget 10R or more, the nearest zone from the past (any distance from 1R) as the exit (PAST_any) vs 5R, by style")
print(far.groupby("style")[["5R", "PAST_any"]].mean().round(2).assign(with_past=far.groupby("style").U.apply(lambda u: u.le(10).sum()), n=far.groupby("style").size()))
print("\nAll styles, target 10R or more: win rate (R > 0)")
print((far[EX] > 0).mean().round(2))
