# Buying with every trend aligned and no zone (Jay 2026-11-29: "trend is up on 30M, 15M and 5M (and 1H) and we have a
# buy signal, but price already left the zone: is it safe to just hop in?"). On the lab 5m exports (6 symbols):
#   SIGNAL  the 5M, 15M, 30M and 1H trends are all UP (the indicator's trend_pack: breaks of structure on closes, from
#           zig zag swings 10 / 2, CONSOLIDATION counted as UP unless STRICT) and the EMA signal is BUY (full candle above
#           the 9 EMA, standing until a full candle below it). Entry at the close of the candle on which all of it first
#           lines up. Sells mirrored.
#   STOP    a tenth of an ATR(14) under the last confirmed 5M swing low (over it for sells)
#   EXIT    the live scalp plan: breakeven at +1R, out on a close back across the 9 EMA, 5R as the cap (and a fixed 2R)
# One trade at a time per symbol; a candle hitting stop and target counts as the stop. The zone trades on the same
# candles (lab_far_target.py valid Scalping setups, same plan) are printed for comparison.
# Usage: python aligned_no_zone_backtest.py <dir with SYMBOL_Scalping.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; ZL, ZR = 10, 2; MAXB = 500

def trend_state(h, l, c):
    n = len(c); ST = np.zeros(n, int); CONS = np.zeros(n, bool); SL1 = np.full(n, np.nan); SH1 = np.full(n, np.nan)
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
        elif up and not np.isnan(pl): up = False; last = pl; sl2 = sl1; sl1 = pl
        elif not up and not np.isnan(pl):
            if pl < last: last = pl; sl1 = pl
        elif not up and not np.isnan(ph): up = True; last = ph; sh2 = sh1; sh1 = ph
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
        CONS[i] = (not np.isnan(sl2) and sl1 >= sl2 and not new_lo) if state == -1 else (not np.isnan(sh2) and sh1 <= sh2 and not new_hi) if state == 1 else False
        ST[i] = state; SL1[i] = sl1; SH1[i] = sh1
    return ST, CONS, SL1, SH1

def htf_state(t, o, h, l, c, rule):
    s = pd.DataFrame({"o": o, "h": h, "l": l, "c": c}, index=pd.to_datetime(t, unit="s", utc=True))
    r = s.resample(rule, label="left", closed="left").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
    st, cons, _, _ = trend_state(r.h.values, r.l.values, r.c.values)
    known = (r.index + pd.Timedelta(rule)).values.astype("datetime64[s]").astype(np.int64)   # closed candles only
    k = np.searchsorted(known, t + 300, side="right") - 1                                     # by the 5m candle's close
    return np.where(k >= 0, st[np.clip(k, 0, None)], 0), np.where(k >= 0, cons[np.clip(k, 0, None)], False)

def walk(o, h, l, c, e9, je, e, d, stop, tgt, ema_exit=True):
    risk = (e - stop) * d; rt = (tgt - e) * d / risk; on = False; st = stop
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk, i
        if fav >= rt: return rt, i
        if ema_exit:
            if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk, i
            if fav >= 1 and not on: on = True; st = e
    return (c[end - 1] - e) * d / risk, end - 1

rows = []
for f in sorted(glob.glob(os.path.join(D, "*_Scalping.csv"))):
    sym = os.path.basename(f).split("_")[0]
    x = pd.read_csv(f); t, o, h, l, c = (x[k].values for k in ("t", "o", "h", "l", "c"))
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
    atr = pd.Series(tr).ewm(alpha=1 / 14, adjust=False).mean().values
    s5, c5, sl5, sh5 = trend_state(h, l, c)
    tf = {k: htf_state(t, o, h, l, c, k) for k in ("15min", "30min", "1h")}
    sig = np.zeros(len(c), int); sg = 0
    for i in range(len(c)):
        if l[i] > e9[i]: sg = 1
        elif h[i] < e9[i]: sg = -1
        sig[i] = sg
    for strict in (False, True):
        for d in (1, -1):
            al = (s5 == d) & (sig == d)
            for k in tf: al &= tf[k][0] == d
            if strict:
                al &= ~c5
                for k in tf: al &= ~tf[k][1]
            busy = -1
            for i in range(250, len(c) - 1):
                if not al[i] or al[i - 1] or i <= busy: continue
                e = c[i]; sw = sl5[i] if d == 1 else sh5[i]
                if np.isnan(sw): continue
                stop = sw - d * 0.1 * atr[i]; risk = (e - stop) * d
                if risk <= 0: continue
                R, xi = walk(o, h, l, c, e9, i + 1, e, d, stop, e + d * 5 * risk)
                R2, _ = walk(o, h, l, c, e9, i + 1, e, d, stop, e + d * 2 * risk, ema_exit=False)
                busy = xi
                rows.append(dict(sym=sym, strict=strict, side="BUY" if d == 1 else "SELL", R=R, R2=R2, risk_atr=risk / atr[i]))
df = pd.DataFrame(rows)
pd.set_option("display.width", 200)
for strict in (False, True):
    g = df[df.strict == strict]
    print(f"\n{'STRICT (no consolidation on any timeframe)' if strict else 'ALL FOUR TRENDS UP / DOWN (consolidation allowed)'} + EMA signal, no zone")
    print(g.groupby("sym").agg(n=("R", "size"), plan=("R", "mean"), win=("R", lambda r: f"{(r > 0).mean():.0%}"), fixed2R=("R2", "mean"), stop_atr=("risk_atr", "median")).round(3).to_string())
    print(f"ALL: {len(g)} trades | live plan {g.R.mean():+.3f}R per trade, win {(g.R > 0).mean():.0%}, total {g.R.sum():+.1f}R | fixed 2R {g.R2.mean():+.3f}R | buys {g[g.side == 'BUY'].R.mean():+.3f}R, sells {g[g.side == 'SELL'].R.mean():+.3f}R")
z = pd.read_pickle(os.path.join(D, "lab_far_target.pkl")); z = z[z["style"] == "Scalping"]
print(f"\nZONE TRADES on the same candles (valid setups, same plan): {len(z)} trades | {z.EMA9_5R.mean():+.3f}R per trade, win {(z.EMA9_5R > 0).mean():.0%}, total {z.EMA9_5R.sum():+.1f}R")
