# Year to date account backtest (Jay 2026-11-29): the full Jay S&D strategy on the indicator's own signals, from
# 2026-01-01 to today, $5000 per symbol, 2% of the account risked per trade (compounding, nothing withdrawn), only setups
# with at least 3:1 to the target. Data: jay_sd_lab.pine (built from jay_sd.pine v271 by make_lab.py) on 1H charts,
# Auto style = 1H entries, 4H and Daily above (5m cannot be loaded back to January on the Essential plan's bar limit).
# Signals, as the indicator's entry_state on a 1H chart:
#   entry type  purity 4 = TOUCH (limit at the near edge on the visit's first candle), purity 2 with the trend = ZONE (at
#               the close of the first candle inside), else EXIT (at the close of the candle back out)
#   GO          TOUCH: the Mid (4H) trend with the zone and the 9 EMA signal with the zone. ZONE / EXIT: score >= 14
#               (score = exported checks + purity + rrr points). Never a reaction, retired or superseded zone.
#   3:1 filter  the indicator's rrr (opposing zone near edge to entry edge, in zone heights) at least 3
# Trade: stop a tenth of the zone past the far edge; breakeven at +1R, then out on a 1H close back across the 9 EMA;
# target the opposing zone. One trade at a time per symbol; a candle hitting stop and target counts as the stop; a trade
# still open today is valued at the last close. FIXED3 = the same entries with a fixed 3R take profit and no EMA exit.
# Usage: python ytd_backtest.py <dir with SYMBOL_1H.csv exports>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; START = pd.Timestamp("2026-01-01", tz="UTC").timestamp(); RISK = 0.02; BAL0 = 5000.0
NAMES = {"BTCUSD": "Bitcoin", "ETHUSD": "Ethereum", "XAUUSD": "Gold", "ES": "S&P 500", "NQ": "Nasdaq 100", "US30": "US30 (Dow)", "USOIL": "Oil"}

def walk(o, h, l, c, e9, je, e, d, stop, tgt, fo, ema_exit=True):
    risk = (e - stop) * d; rt = (tgt - e) * d / risk; on = False; st = stop
    for i in range(je, len(c)):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        if i == je and fo is not None: fav = fo / risk
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk, i, "stop" if not on else "breakeven"
        if fav >= rt: return rt, i, "target"
        if ema_exit:
            if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk, i, "9 EMA"
            if fav >= 1 and not on: on = True; st = e
    return (c[-1] - e) * d / risk, len(c) - 1, "open"

out = []; trades = []
for f in sorted(glob.glob(os.path.join(D, "*_1H.csv"))):
    sym = os.path.basename(f).split("_")[0]
    x = pd.read_csv(f); t, o, h, l, c = (x[k].values for k in ("t", "o", "h", "l", "c"))
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    sig = []
    for side in ("s", "d"):
        sup = side == "s"; d = -1 if sup else 1
        ev = x[side + "_ev"].values
        for j in np.nonzero(~np.isnan(ev))[0]:
            g = lambda k: x[f"{side}_{k}"].values[j]
            e_, top, btm = int(ev[j]), g("top"), g("btm"); hgt = top - btm
            if not hgt > 0: continue
            near = btm if sup else top; far = top if sup else btm
            pur, trend, ema, tgt, fl = int(g("pur")), int(g("trend")), int(g("ema")), g("tgt"), int(g("flags"))
            if np.isnan(tgt) or fl & 7: continue
            rrr = (tgt - near) * d / hgt
            if rrr < 3: continue
            total = int(g("score")) + pur + (4 if rrr >= 5 else 2)
            et = "TOUCH" if pur == 4 else "ZONE" if pur == 2 and trend == 4 else "EXIT"
            if et == "TOUCH":
                if not (e_ % 2 == 1 and trend == 4 and ema == 1): continue
                e = near if (o[j] - near) * d > 0 else o[j]
                fo = None if ((c[j] > o[j]) if d == 1 else (c[j] < o[j])) else max((c[j] - e) * d, 0.0)
                je = j
            elif et == "ZONE":
                if not (e_ % 4 >= 2 and not np.isnan(g("zc")) and total >= 14): continue
                je, e, fo = j + 1, g("zc"), None
            else:
                if not (e_ >= 4 and not np.isnan(g("x")) and total >= 14): continue
                je, e, fo = j + 1, g("x"), None
            if je >= len(c) or t[min(je, len(t) - 1)] < START: continue
            stop = far - d * 0.1 * hgt
            if (e - stop) * d <= 0 or (tgt - e) * d <= 0: continue
            sig.append((je, e, d, stop, tgt, fo, et, side, total, rrr))
    sig.sort(key=lambda s: s[0])
    for mode in ("STRATEGY", "FIXED3"):
        bal, peak, mdd, busy, n, wins = BAL0, BAL0, 0.0, -1, 0, 0
        for je, e, d, stop, tgt, fo, et, side, total, rrr in sig:
            if je <= busy: continue
            if mode == "FIXED3": tgt = e + d * 3 * (e - stop) * d
            R, xi, how = walk(o, h, l, c, e9, je, e, d, stop, tgt, fo, ema_exit=mode == "STRATEGY")
            pnl = bal * RISK * R; bal += pnl; peak = max(peak, bal); mdd = max(mdd, (peak - bal) / peak)
            busy = xi; n += 1; wins += R > 0
            if mode == "STRATEGY":
                trades.append(dict(sym=sym, entry=pd.Timestamp(t[je], unit="s").strftime("%Y-%m-%d %H:%M"), exit=pd.Timestamp(t[xi], unit="s").strftime("%Y-%m-%d %H:%M"),
                                   side="SELL" if side == "s" else "BUY", type=et, score=total, rrr=round(rrr, 1), R=round(R, 2), how=how, pnl=round(pnl, 2), balance=round(bal, 2)))
        out.append(dict(mode=mode, symbol=NAMES.get(sym, sym), trades=n, win=f"{wins / n:.0%}" if n else "-", end=round(bal, 2), profit=round(bal - BAL0, 2), ret=f"{(bal / BAL0 - 1):+.1%}", max_dd=f"{mdd:.1%}"))
res = pd.DataFrame(out); tr = pd.DataFrame(trades)
tr.to_csv(os.path.join(D, "ytd_trades.csv"), index=False)
pd.set_option("display.width", 200)
for mode in ("STRATEGY", "FIXED3"):
    r = res[res["mode"] == mode].drop(columns="mode")
    print(f"\n{mode}: $5,000 per symbol, 2% risk, setups 3:1 or better, 2026-01-01 to today")
    print(r.to_string(index=False))
    print(f"TOTAL: start ${BAL0 * len(r):,.0f} -> ${r.end.sum():,.2f}  (profit ${r.profit.sum():+,.2f}, {r.end.sum() / (BAL0 * len(r)) - 1:+.1%})")
print("\nexits (strategy):", tr.how.value_counts().to_dict())
print("entry types (strategy):", tr.type.value_counts().to_dict())
print("R per trade (strategy): mean", round(tr.R.mean(), 3), "| by type", tr.groupby("type").R.mean().round(2).to_dict())
