# Second touches on scalps (Jay 2026-11-29: BTC 5M 59794-59874, first touch at 15:25 ran +1.3R and came back to breakeven,
# the 16:10 second touch then ran again and One And Done skipped it). Zones: the indicator's exact Scalping (5m) zones
# (jay_sd_lab.pine exports). Every zone whose FIRST touch was a valid setup (score at the GO line with its purity and
# rrr, 9 EMA agreeing, not a reaction / retired / superseded zone) is followed to its SECOND touch (the next visit
# start). Both touches traded the same way: limit at the near edge, stop a tenth of the zone past the far edge, the live
# plan (breakeven at +1R, out on a close back across the 9 EMA, target = the indicator's opposing zone, 5R when 10R+
# away). Second touch splits: by how the first touch ended and how far it ran, by the second touch's own score, and
# by the time between the touches. A candle hitting stop and target counts as the stop.
# Usage: python lab_second_touch.py <dir with SYMBOL_Scalping.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 500

def walk(o, h, l, c, e9, je, e, d, stop, tgt, fo):
    risk = (e - stop) * d; rt = (tgt - e) * d / risk; on = False; st = stop; mfe = 0.0
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == je and fo is not None: fav = fo / risk
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk, mfe
        mfe = max(mfe, fav)
        if fav >= rt: return rt, mfe
        if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk, mfe
        if fav >= 1 and not on: on = True; st = e
    return (c[end - 1] - e) * d / risk, mfe

rows = []
for f in sorted(glob.glob(os.path.join(D, "*_Scalping.csv"))):
    sym = os.path.basename(f).split("_")[0]
    x = pd.read_csv(f); o, h, l, c, t = (x[k].values for k in ("o", "h", "l", "c", "t"))
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    for side in ("s", "d"):
        sup = side == "s"; d = -1 if sup else 1
        ev = x[side + "_ev"].values
        visits = {}
        for j in np.nonzero(~np.isnan(ev))[0]:
            if int(ev[j]) % 2 != 1: continue               # visit starts only
            key = (x[side + "_top"].values[j], x[side + "_btm"].values[j])
            visits.setdefault(key, []).append(j)
        for (top, btm), js in visits.items():
            hgt = top - btm
            if not hgt > 0 or len(js) < 1: continue
            near = btm if sup else top; far = top if sup else btm
            def setup(j):
                g = lambda k: x[f"{side}_{k}"].values[j]
                pur, ema, tgt, fl, vis = int(g("pur")), int(g("ema")), g("tgt"), int(g("flags")), int(g("vis"))
                rrr = np.nan if np.isnan(tgt) else (tgt - near) * d / hgt
                total = int(g("score")) + pur + (0 if np.isnan(rrr) else 4 if rrr >= 5 else 2 if rrr >= 3 else 0)
                return dict(pur=pur, ema=ema, tgt=tgt, fl=fl, vis=vis, total=total)
            def trade(j, tgt):
                e = near if (o[j] - near) * d > 0 else o[j]
                fo = None if ((c[j] > o[j]) if d == 1 else (c[j] < o[j])) else max((c[j] - e) * d, 0.0)
                stop = far - d * 0.1 * hgt; risk = (e - stop) * d
                if risk <= 0 or np.isnan(tgt) or (tgt - e) * d <= 0: return None, None
                tp = e + d * 5 * risk if (tgt - e) * d / risk >= 10 else tgt
                return walk(o, h, l, c, e9, j, e, d, stop, tp, fo)
            j1 = js[0]; s1 = setup(j1)
            if s1["vis"] != 1 or s1["fl"] & 7 or s1["total"] < 16 or s1["ema"] != 1: continue
            r1, mfe1 = trade(j1, s1["tgt"])
            if r1 is None: continue
            r = dict(sym=sym, side=side, R1=r1, mfe1=mfe1, has2=len(js) > 1)
            if len(js) > 1:
                j2 = js[1]; s2 = setup(j2)
                r2, mfe2 = trade(j2, s2["tgt"])
                if r2 is not None:
                    r.update(R2=r2, pur2=s2["pur"], ema2=s2["ema"], total2=s2["total"], gap=j2 - j1,
                             valid2=s2["total"] >= 16 and s2["ema"] == 1 and not s2["fl"] & 7)
            rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_second_touch.pkl"))
st = df.dropna(subset=["R2"]).copy()
pd.set_option("display.width", 200)
agg = lambda g: pd.Series(dict(n=len(g), avg=round(g.R2.mean(), 3), win=f"{(g.R2 > 0).mean():.0%}", total=round(g.R2.sum(), 1)))
print(f"valid first touches: {len(df)}, mean R {df.R1.mean():+.3f}; zones that got a second touch: {len(st)} ({len(st) / len(df):.0%})")
print("\n1) Second touch, all")
print(agg(st).to_string())
st["first"] = np.select([st.R1 <= -0.99, st.mfe1 >= 1], ["stopped -1R", "ran +1R or more"], "under +1R, not stopped")
print("\n2) By how the first touch went")
print(st.groupby("first").apply(agg).to_string())
st["run"] = pd.cut(st.mfe1, [-1, 1, 2, 3, 1e9], labels=["<1R", "1-2R", "2-3R", "3R+"])
print("\n3) By how far the first touch ran")
print(st.groupby("run", observed=True).apply(agg).to_string())
print("\n4) By the second touch's own GO check (score at the line with its lower purity, EMA agreeing)")
print(st.groupby("valid2").apply(agg).to_string())
print("\n5) By purity at the second touch (how deep the first visit went: 2 = under half way, 0 = deeper)")
print(st.groupby("pur2").apply(agg).to_string())
st["gapb"] = pd.cut(st.gap, [0, 6, 12, 36, 1e9], labels=["<30 min", "30-60 min", "1-3 h", "3h+"])
print("\n6) By time between the touches")
print(st.groupby("gapb", observed=True).apply(agg).to_string())
print("\n7) Jay's case (first touch ran +1R, ended at breakeven or better), by symbol")
jc = st[(st.mfe1 >= 1) & (st.R1 > -0.99)]
print(jc.groupby("sym").apply(agg).to_string())
