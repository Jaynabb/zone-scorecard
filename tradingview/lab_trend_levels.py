# Trades that have to pass a trend change level on the way to the exit (Jay 2026-11-29): does price reject there and
# stop us, bust through, or break and retest? Trades: the indicator's valid setups on its exact zones (as
# lab_far_target.py) with the live plan (stop a tenth of the zone past the far edge, breakeven at +1R, out on a close
# back across the 9 EMA, target = the opposing zone or 5R when it is 10R+ away).
# Trend change levels: the indicator's trend_pack ported (zig zag swings 10 left / 2 right, breaks on closes, control
# point, consolidation) and tl_levels (the UP price and the DOWN price), on
#   own     the entry timeframe (the export's candles)
#   higher  the style's Mid and High (resampled from the export: Scalping 30m / 1h, Day 4h / D, Swing D / W, Longer W / M)
#   lower   one step down, from the next export (Day <- 5m Scalping, Swing <- 1h Day, Longer <- 4h Swing), where it overlaps
# each read as last known before the entry candle opens (closed candles only). A level is IN THE PATH when it sits
# between the entry and the target. For the nearest one: did price reach it, close through it, come back to retest it,
# and how did the trade end. Also tried: take profit at that level when it is at least 1R away (TPL).
# Usage: python lab_trend_levels.py <dir with SYMBOL_Style.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 500; ZL, ZR = 10, 2
GO = {"Scalping": (16, True), "Day": (14, False), "Swing": (14, False), "Longer": (14, False)}
HTF = {"Scalping": ("30min", "1h"), "Day": ("4h", "1D"), "Swing": ("1D", "W-SUN"), "Longer": ("W-SUN", "MS")}
LOWER = {"Day": "Scalping", "Swing": "Day", "Longer": "Swing"}

def trend_levels(h, l, c):
    n = len(c); UP = np.full(n, np.nan); DN = np.full(n, np.nan)
    up = False; sh1 = sh2 = sl1 = sl2 = last = cp = lo_s = hi_s = np.nan; state = 0
    for i in range(n):
        ph = pl = np.nan
        if i >= ZL + ZR:
            k = i - ZR
            if h[k] == h[k - ZL:i + 1].max(): ph = h[k]
            if l[k] == l[k - ZL:i + 1].min(): pl = l[k]
        if np.isnan(last): last = c[i]
        psh1, psl1 = sh1, sl1
        if up and not np.isnan(ph):
            if ph > last: last = ph; sh1 = ph
        elif up and not np.isnan(pl):
            up = False; last = pl; sl2 = sl1; sl1 = pl
        elif not up and not np.isnan(pl):
            if pl < last: last = pl; sl1 = pl
        elif not up and not np.isnan(ph):
            up = True; last = ph; sh2 = sh1; sh1 = ph
        if not (sl1 == psl1 or (np.isnan(sl1) and np.isnan(psl1))): lo_s = np.nan
        if not (sh1 == psh1 or (np.isnan(sh1) and np.isnan(psh1))): hi_s = np.nan
        lo_s = l[i] if np.isnan(lo_s) else min(lo_s, l[i]); hi_s = h[i] if np.isnan(hi_s) else max(hi_s, h[i])
        if state == -1 and not np.isnan(ph) and (np.isnan(cp) or ph < cp): cp = ph
        if state == 1 and not np.isnan(pl) and (np.isnan(cp) or pl > cp): cp = pl
        res = cp if state == -1 and not np.isnan(cp) else sh1
        sup = cp if state == 1 and not np.isnan(cp) else sl1
        if state != 1 and not np.isnan(res) and c[i] > res: state = 1; cp = sl1
        elif state != -1 and not np.isnan(sup) and c[i] < sup: state = -1; cp = sh1
        new_lo = not np.isnan(sl1) and lo_s < sl1; new_hi = not np.isnan(sh1) and hi_s > sh1
        cons = (not np.isnan(sl2) and sl1 >= sl2 and not new_lo) if state == -1 else (not np.isnan(sh2) and sh1 <= sh2 and not new_hi) if state == 1 else False
        UP[i] = cp if state == -1 else sh1 if (state == 1 and cons) or state == 0 else np.nan
        DN[i] = cp if state == 1 else sl1 if (state == -1 and cons) or state == 0 else np.nan
    return UP, DN

def levels_at(df_t, o, h, l, c, rule, sec):
    # levels of a timeframe built from (t, ohlc) candles, keyed by the time they become known (candle close)
    s = pd.DataFrame({"o": o, "h": h, "l": l, "c": c}, index=pd.to_datetime(df_t, unit="s", utc=True))
    if rule:
        s = s.resample(rule, label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
        end = s.index.to_series().shift(-1).fillna(s.index[-1] + (s.index[-1] - s.index[-2]))
    else:
        end = s.index.to_series() + pd.Timedelta(seconds=sec)
    UP, DN = trend_levels(s.h.values, s.l.values, s.c.values)
    return pd.DataFrame({"known": (end.values.astype("datetime64[s]").astype(np.int64)), "UP": UP, "DN": DN}).sort_values("known")

def at(tbl, t0):
    k = np.searchsorted(tbl.known.values, t0, side="right") - 1
    return (np.nan, np.nan) if k < 0 else (tbl.UP.values[k], tbl.DN.values[k])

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
    t, o, h, l, c = (x[k].values for k in ("t", "o", "h", "l", "c"))
    sec = int(pd.Series(np.diff(t)).mode()[0])
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    tabs = {"own": levels_at(t, o, h, l, c, None, sec)}
    for nm, rule in zip(("mid", "high"), HTF[style]): tabs[nm] = levels_at(t, o, h, l, c, rule, sec)
    lf = os.path.join(D, f"{sym}_{LOWER.get(style, '')}.csv")
    if style in LOWER and os.path.exists(lf):
        y = pd.read_csv(lf); ysec = int(pd.Series(np.diff(y.t.values)).mode()[0])
        tabs["lower"] = levels_at(y.t.values, y.o.values, y.h.values, y.l.values, y.c.values, None, ysec)
        low_span = (y.t.values[0] + 200 * ysec, y.t.values[-1])
    go_min, need_ema = GO[style]
    for side in ("s", "d"):
        sup = side == "s"; d = -1 if sup else 1
        ev = x[side + "_ev"].values
        for j in np.nonzero(~np.isnan(ev))[0]:
            g = lambda k: x[f"{side}_{k}"].values[j]
            e_, top, btm = int(ev[j]), g("top"), g("btm"); hgt = top - btm
            if not hgt > 0 or j < 50: continue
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
            TR = (tp - e) * d / risk
            R, xi = walk(o, h, l, c, e9, je, e, d, stop, tp, fo)
            r = dict(sym=sym, style=style, R=R, TR=TR, has_lower="lower" in tabs and low_span[0] <= t[je] <= low_span[1])
            path = []
            for nm, tb in tabs.items():
                if nm == "lower" and not r["has_lower"]: continue
                for lv in at(tb, t[je]):
                    if not np.isnan(lv) and 0 < (lv - e) * d / risk < TR: path.append(((lv - e) * d / risk, nm, lv))
                    if not np.isnan(lv) and -1 < (lv - e) * d / risk <= 0: r["behind_" + nm] = True
            r["n_path"] = len(path)
            if path:
                dist, nm, lv = min(path)
                r.update(dist=dist, cls="higher" if nm in ("mid", "high") else nm, tf=nm)
                # behaviour at the level, followed to the trade's exit
                reach = cross = retest = False
                for i in range(je, xi + 1):
                    if not reach and ((h[i] >= lv) if d == 1 else (l[i] <= lv)): reach = True
                    if reach and not cross and ((c[i] > lv) if d == 1 else (c[i] < lv)): cross = True; continue
                    if cross and not retest and ((l[i] <= lv) if d == 1 else (h[i] >= lv)): retest = True
                r.update(reach=reach, cross=cross, retest=retest)
                r["TPL"] = walk(o, h, l, c, e9, je, e, d, stop, lv, fo)[0] if dist >= 1 else R
                # a near level (within 1R, 2R on Scalping): skip the touch and enter on the first close through the level
                # instead (within 50 candles, cancelled if the stop is hit first), same stop and target, R on the new risk
                if dist < (2 if style == "Scalping" else 1):
                    r["WAIT"] = 0.0; r["wait_fill"] = False
                    for i in range(je, min(je + 50, len(c) - 1)):
                        if (l[i] <= stop) if d == 1 else (h[i] >= stop): break
                        if (c[i] - lv) * d > 0:
                            if (tp - c[i]) * d > 0:
                                rw, _ = walk(o, h, l, c, e9, i + 1, c[i], d, stop, tp, None)
                                r["WAIT"] = rw; r["wait_fill"] = True; r["wait_x"] = (c[i] - stop) * d / risk
                            break
            else:
                r["TPL"] = R
            rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_trend_levels.pkl"))
pd.set_option("display.width", 230); pd.set_option("display.max_columns", 30)
df["path"] = np.where(df.n_path > 0, "level in path", "clear path")
print("1) Mean R per trade: clear path vs a trend change level between entry and target (n)")
print(df.groupby(["style", "path"]).R.agg(["mean", "count"]).round(3).unstack())
lv = df[df.n_path > 0].copy(); lv[["reach", "cross", "retest"]] = lv[["reach", "cross", "retest"]].astype(bool)
lv["bucket"] = pd.cut(lv.dist, [0, 1, 2, 3, 5, 1e9], labels=["<1R", "1-2R", "2-3R", "3-5R", "5R+"])
print("\n2) Nearest level in the path: mean R by how far it is from the entry (n)")
print(lv.groupby(["style", "bucket"], observed=True).R.agg(["mean", "count"]).round(2).unstack())
print("\n3) ... by which timeframe it comes from (n)")
print(lv.groupby(["style", "tf"]).R.agg(["mean", "count"]).round(2).unstack())
print("\n4) What price does at the nearest level (share of trades with one) and the R in each case")
out = []
for style, g2 in lv.groupby("style"):
    nr = g2[~g2.reach]; rj = g2[g2.reach & ~g2.cross]; bt = g2[g2.cross & ~g2.retest]; rt = g2[g2.cross & g2.retest]
    out.append(dict(style=style, never_reached=f"{len(nr) / len(g2):.0%} {nr.R.mean():+.2f}R", rejected=f"{len(rj) / len(g2):.0%} {rj.R.mean():+.2f}R",
                    broke_no_retest=f"{len(bt) / len(g2):.0%} {bt.R.mean():+.2f}R", broke_then_retest=f"{len(rt) / len(g2):.0%} {rt.R.mean():+.2f}R"))
print(pd.DataFrame(out).set_index("style").to_string())
print("\n   of the trades that reached the level: share that closed through it, by distance")
rc = lv[lv.reach]
print(rc.groupby(["style", "bucket"], observed=True).cross.mean().round(2).unstack())
print("\n5) Take profit at the nearest level when it is 1R+ away (TPL) vs the live plan, trades with a level in the path")
print(lv.groupby("style")[["R", "TPL"]].mean().round(3).assign(n=lv.groupby("style").size()))
print("\n7) Near level (within 1R, 2R on Scalping): take the touch anyway / pass / wait for a close through the level")
nr = lv[lv.WAIT.notna()].copy(); nr["wait_fill"] = nr.wait_fill.astype(bool)
print(nr.groupby("style").apply(lambda g: pd.Series(dict(n=len(g), take=g.R.mean(), pass_=0.0, wait_per_setup=g.WAIT.mean(),
      filled=g.wait_fill.mean(), wait_per_fill=g[g.wait_fill].WAIT.mean(), wait_win=(g[g.wait_fill].WAIT > 0).mean(),
      stop_x=g[g.wait_fill].wait_x.median()))).round(2).to_string())
print("\n6) A level just behind the entry (within 1R on the stop side), mean R (n)")
for k in ("own", "mid", "high", "lower"):
    col = "behind_" + k
    if col in df: print(k, df.assign(b=df[col].fillna(False)).groupby(["style", "b"]).R.agg(["mean", "count"]).round(2).unstack().to_string().replace("\n", "\n   "))
