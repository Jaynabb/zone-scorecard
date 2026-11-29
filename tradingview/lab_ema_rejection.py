# Does a rejection of the EMA mean price keeps going that way, and what stop holds the shakeout? (Jay 2026-11-29)
# On every candle of the lab exports (6 symbols, 4 styles; Scalping 5m, Day 1h, Swing 4h, Longer D):
#   REJ  rejection: the candle before closed on one side of the EMA, this candle's wick pokes through it and it closes
#        back on the same side (bull: prev close > EMA, low < EMA, close > EMA; bear mirrored). Trade in that direction.
#   BASE every candle closing on the same side as the candle before with no poke (just riding above / below), the
#        coin to beat.
#   REJ+T  bull rejections of the 9 EMA with the close above the 200 EMA (bear mirrored), with the bigger trend.
# Entry at the rejection candle's close. Target fixed in price at 2 ATR(14) from the entry so every stop chases the same
# move; stops:
#   WICK     just past the rejection wick              WICK+.25 / WICK+.5 / WICK+1   a quarter / half / 1 ATR past it
#   EMA+.5   half an ATR past the EMA                   ATR1 / ATR2                   1 / 2 ATR from the entry
# Per stop: how often the target comes first (survived), and R per dollar risked (win = target distance / risk, loss = -1;
# neither in 100 candles = closed there). A candle hitting both counts as the stop.
# Usage: python lab_ema_rejection.py <dir with SYMBOL_Style.csv files>
import sys, glob, os, numpy as np, pandas as pd
D = sys.argv[1]; MAXB = 100; TGT = 2.0
STOPS = ["WICK", "WICK+.25", "WICK+.5", "WICK+1", "EMA+.5", "ATR1", "ATR2"]

def outcome(h, l, c, i0, e, d, stop, tgt):
    risk = (e - stop) * d
    if risk <= 0: return np.nan, np.nan
    rw = (tgt - e) * d / risk
    end = min(i0 + MAXB, len(c))
    hh, ll = h[i0:end], l[i0:end]
    s = np.nonzero((ll <= stop) if d == 1 else (hh >= stop))[0]; t = np.nonzero((hh >= tgt) if d == 1 else (ll <= tgt))[0]
    s = s[0] if len(s) else 10**9; t = t[0] if len(t) else 10**9
    if s == t == 10**9: return (c[end - 1] - e) * d / risk, 0.0
    return (-1.0, 0.0) if s <= t else (rw, 1.0)

rows = []
for f in sorted(glob.glob(os.path.join(D, "*_*.csv"))):
    sym, style = os.path.basename(f)[:-4].split("_")
    x = pd.read_csv(f); o, h, l, c = (x[k].values for k in ("o", "h", "l", "c")); n = len(c)
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
    atr = pd.Series(tr).ewm(alpha=1 / 14, adjust=False).mean().values
    E = {9: pd.Series(c).ewm(span=9, adjust=False).mean().values, 200: pd.Series(c).ewm(span=200, adjust=False).mean().values}
    rng = np.random.default_rng(1)
    for span, em in E.items():
        for i in range(210, n - 2):
            a = atr[i]
            if not a > 0: continue
            for d in (1, -1):
                prev_side = (c[i - 1] - em[i - 1]) * d > 0
                if not prev_side or (c[i] - em[i]) * d <= 0: continue
                poke = (l[i] < em[i]) if d == 1 else (h[i] > em[i])
                if not poke and rng.random() > 0.15: continue          # sample the riding candles
                kind = "REJ" if poke else "BASE"
                trend = (c[i] - E[200][i]) * d > 0
                e = c[i]; wick = l[i] if d == 1 else h[i]; tgt = e + d * TGT * a
                st = {"WICK": wick - d * 0.02 * a, "WICK+.25": wick - d * 0.25 * a, "WICK+.5": wick - d * 0.5 * a, "WICK+1": wick - d * a,
                      "EMA+.5": em[i] - d * 0.5 * a, "ATR1": e - d * a, "ATR2": e - d * 2 * a}
                r = dict(sym=sym, style=style, ema=span, kind=kind, trend=trend, d=d)
                for k, sp in st.items():
                    r[k], r["w_" + k] = outcome(h, l, c, i + 1, e, d, sp, tgt)
                rows.append(r)
df = pd.DataFrame(rows); df.to_pickle(os.path.join(D, "lab_ema_rejection.pkl"))
pd.set_option("display.width", 230); pd.set_option("display.max_columns", 30)
print("1) Does the rejection keep going? Share reaching +2 ATR before the stop, rejection vs riding candles (n)")
for span in (9, 200):
    g = df[df.ema == span]
    t = g.groupby(["style", "kind"])[["w_" + s for s in STOPS]].mean().round(2)
    t.columns = STOPS; t["n"] = g.groupby(["style", "kind"]).size()
    print(f"\n{span} EMA"); print(t.to_string())
print("\n2) R per dollar risked by stop, rejections only (riding candles in brackets)")
for span in (9, 200):
    out = []
    for style, g in df[df.ema == span].groupby("style"):
        rj, bs = g[g.kind == "REJ"], g[g.kind == "BASE"]
        out.append(dict(style=style, **{s: f"{rj[s].mean():+.3f} ({bs[s].mean():+.3f})" for s in STOPS}))
    print(f"\n{span} EMA"); print(pd.DataFrame(out).set_index("style").to_string())
print("\n3) 9 EMA rejections with / against the 200 EMA trend: R per dollar risked")
g = df[(df.ema == 9) & (df.kind == "REJ")]
print(g.groupby(["style", "trend"])[STOPS].mean().round(3).assign(n=g.groupby(["style", "trend"]).size()).to_string())
print("\n4) 9 EMA rejections by symbol, best stop per style marked: R per dollar risked, WICK+.5")
print(g.groupby(["style", "sym"])[["WICK", "WICK+.5", "WICK+1", "ATR2"]].mean().round(3).to_string())
