# Exit at a higher timeframe zone, and count it in the risk to reward score? (Jay 2026-11-29)
# Every first touch of an entry timeframe zone (zones, score and Mid trend as scored_entry_backtest.py: limit at the near
# edge, stop a tenth of the zone past the far edge, 9 EMA agreeing on Scalping). Opposing zones ahead of the near edge,
# known and unbroken at the touch, on each of the three timeframes:
#   OWN    the old rule: the nearest entry timeframe zone, else the nearest Mid, else the nearest High
#   FIRST  the live rule since v265: the nearest of all three timeframes
# Both with the live take profit cap: a target 10R or more away (or none) is replaced by 5R.
# Exits compared on the trades where the two rules differ (a Mid / High zone sits before the own timeframe target),
# then the score: rrr points (>= 5 zone heights 4, >= 3: 2) from each rule's target, valid = score at the GO line, each
# rule trading its own valid set with its own target. A candle hitting stop and target counts as the stop; a trade open
# after 500 candles is closed there.
# Usage: python htf_target_backtest.py <datadir>      (the data dir of scored_entry_backtest.py: SYMBOL_5m/1h/1d.csv)
import sys, numpy as np, pandas as pd
DATA = sys.argv[1]
base = open(__file__.replace("htf_target_backtest.py", "scored_entry_backtest.py")).read()
g = {"__name__": "lib"}; sys.argv = [sys.argv[0], DATA]
exec(base.split("for style, lo, mid, hi, go_min, need_ema in STYLES:")[0], g)
load, zones, broken_at, score, first_touch = (g[x] for x in ("load", "zones", "broken_at", "score", "first_touch"))
mid_trend, high_range, SYMS, STYLES, MAXB = g["mid_trend"], g["high_range"], g["SYMS"], g["STYLES"], g["MAXB"]

def walk(o, h, l, c, j, e, d, risk, tgt):
    rt = (tgt - e) * d / risk
    end = min(j + MAXB, len(c))
    for i in range(j, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == j and not ((c[i] > o[i]) if d == 1 else (c[i] < o[i])): fav = max((c[i] - e) * d / risk, 0.0)
        adv = ((l[i] - e) if d == 1 else (e - h[i])) / risk
        if adv <= -1: return -1.0
        if fav >= rt: return rt
    return (c[end - 1] - e) * d / risk

def htf_live(Z, idx, step, Lt):
    # higher timeframe zones as (known from, broken at) chart times
    out = []
    for z in Z:
        kt = idx[z["k"]] + step
        bt = idx[z["brk"]] + step if z["brk"] < len(idx) else pd.Timestamp.max.tz_localize("UTC")
        out.append((z["sup"], z["top"], z["btm"], kt, bt))
    return out

def nearest(zs, sup, near, d, t0):
    best = None
    for (zs_sup, top, btm, kt, bt) in zs:
        if zs_sup == sup or not (kt <= t0 < bt): continue
        ne = top if sup else btm
        if (ne - near) * d > 0 and (best is None or (ne - near) * d < (best - near) * d): best = ne
    return best

rows = []
for style, lo, mid, hi, go_min, need_ema in STYLES:
    for s in SYMS:
        L, M, H = load(s, lo), load(s, mid), load(s, hi)
        if len(L) < 300 or len(M) < 60 or len(H) < 25: continue
        o, h, l, c = [L[x].values for x in ("Open", "High", "Low", "Close")]; t = L.index
        trend = mid_trend(t, M); rT, rB = high_range(t, H)
        e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
        sig = np.where(c > e9, 1, np.where(c < e9, -1, 0))
        lz = zones(o, h, l, c, pd.Series(np.abs(c - o)).rolling(20).median().values)
        for z in lz: z["brk"] = broken_at(z, c, z["k"] + 1)
        hz = {}
        for nm, X in (("M", M), ("H", H)):
            xo, xh, xl, xc = [X[k].values for k in ("Open", "High", "Low", "Close")]
            Z = zones(xo, xh, xl, xc, pd.Series(np.abs(xc - xo)).rolling(20).median().values)
            for z in Z: z["brk"] = broken_at(z, xc, z["k"] + 1)
            hz[nm] = htf_live(Z, X.index, X.index.to_series().diff().median(), t)
        for z in lz:
            j = first_touch(z, o, h, l, c, z["k"] + 1)
            if j is None or j < 1: continue
            d = -1 if z["sup"] else 1; hgt = z["top"] - z["btm"]
            near = z["btm"] if z["sup"] else z["top"]
            if need_ema and sig[j - 1] != d: continue
            rng = (None, None) if np.isnan(rT[j - 1]) else (rT[j - 1], rB[j - 1])
            total, s_tr, own = score(z, lz, None, j, j, (h, l, c), trend[j - 1], rng)
            pts = lambda tg: 0 if tg is None else 4 if (tg - near) * d / hgt >= 5 else 2 if (tg - near) * d / hgt >= 3 else 0
            basis = total - pts(own)
            m_t, h_t = nearest(hz["M"], z["sup"], near, d, t[j]), nearest(hz["H"], z["sup"], near, d, t[j])
            old = own if own is not None else m_t if m_t is not None else h_t
            cands = [x for x in (own, m_t, h_t) if x is not None]
            first = min(cands, key=lambda x: (x - near) * d) if cands else None
            e = near if (o[j] - near) * d > 0 else o[j]
            risk = (e - (near - d * 1.1 * hgt)) * d
            if risk <= 0: continue
            def capped(tg):
                r = None if tg is None else (tg - e) * d / risk
                return e + d * 5 * risk if r is None or r >= 10 or r <= 0 else tg
            r = dict(style=style, sym=s, basis=basis, s_tr=s_tr,
                     R_old=np.nan if old is None else (old - e) * d / risk, R_first=np.nan if first is None else (first - e) * d / risk,
                     src="own" if first is not None and first == own else "M" if first is not None and first == m_t else "H" if first is not None else "none",
                     differ=old != first)
            r["OLD"] = walk(o, h, l, c, j, e, d, risk, capped(old))
            r["FIRST"] = walk(o, h, l, c, j, e, d, risk, capped(first))
            r["valid_old"] = basis + pts(old) >= go_min
            r["valid_first"] = basis + pts(first) >= go_min
            rows.append(r)
    print(style, "done", flush=True)
df = pd.DataFrame(rows)
df.to_pickle(DATA.rstrip("/") + "/htf_target_backtest.pkl")
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 20)
print("\n1) EXITS: trades where a Mid / High zone sits before the old target (all first touches, mean R per trade)")
dd = df[df.differ]
print(dd.groupby(["style", "src"])[["OLD", "FIRST"]].mean().round(2).assign(n=dd.groupby(["style", "src"]).size()))
print("\n   same, valid setups only (old scoring)")
dv = dd[dd.valid_old]
print(dv.groupby("style")[["OLD", "FIRST"]].mean().round(2).assign(n=dv.groupby("style").size(), win_old=dv.groupby("style").OLD.apply(lambda x: (x > 0).mean()).round(2), win_first=dv.groupby("style").FIRST.apply(lambda x: (x > 0).mean()).round(2)))
print("\n2) SCORE: each rule's valid set traded with its own target")
out = []
for style, g2 in df.groupby("style"):
    a, b = g2[g2.valid_old], g2[g2.valid_first]
    out.append(dict(style=style, n_old=len(a), avg_old=a.OLD.mean(), total_old=a.OLD.sum(), n_first=len(b), avg_first=b.FIRST.mean(), total_first=b.FIRST.sum(),
                    dropped=len(g2[g2.valid_old & ~g2.valid_first]), dropped_avg=g2[g2.valid_old & ~g2.valid_first].OLD.mean(),
                    added=len(g2[~g2.valid_old & g2.valid_first]), added_avg=g2[~g2.valid_old & g2.valid_first].FIRST.mean()))
print(pd.DataFrame(out).set_index("style").round(2))
print("\n   by symbol, valid sets, avg R (old / first)")
sy = []
for (style, sym), g2 in df.groupby(["style", "sym"]):
    sy.append(dict(style=style, sym=sym, old=g2[g2.valid_old].OLD.mean(), first=g2[g2.valid_first].FIRST.mean(), n_old=g2.valid_old.sum(), n_first=g2.valid_first.sum()))
print(pd.DataFrame(sy).set_index(["style", "sym"]).round(2))
