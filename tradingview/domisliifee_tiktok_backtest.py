# Tap and BOS study from the domisliifee rules, written so nothing repaints.
# Long: higher timeframe last structure break is up. A 4/4 pivot low is a lower low only after
# 4 right bars have closed. The zone is that candle's high to low. A later close above the zone high
# is the breakout. Price must then tap the zone without trading through the zone low. Entry is a later
# close back above the swing high made after the breakout. Short is the mirror.
# Usage: python tap_bos_study.py <data dir>
# Writes domisliifee_tiktok_report.txt next to this script.
import os, sys
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = sys.argv[1] if len(sys.argv) > 1 else "/tmp/go_data"
sys.argv = [sys.argv[0], DATA]
sys.path.insert(0, HERE)
import go_winrate_study as base

MARKETS = ["ES", "NQ", "GC", "SPX", "NDX"]
# entry timeframe, higher timeframe used for the structure filter
PAIRS = [
    ("5m", "60m", "5m entry, 1H structure"),
    ("5m", "4h", "5m entry, 4H structure"),
    ("15m", "60m", "15m entry, 1H structure"),
    ("15m", "4h", "15m entry, 4H structure"),
    ("60m", "4h", "1H entry, 4H structure"),
    ("60m", "1d", "1H entry, Daily structure"),
]
PIVOT = 4
HTF_SWING = 7
MAX_HOLD = 400
ENTRY_SEC = {"5m": 300, "15m": 900, "60m": 3600}
HTF_SEC = {"60m": 3600, "4h": 14400, "1d": 86400}


def structure_side(df, swing=HTF_SWING):
    h, l, c = df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float)
    n = len(c)
    side = np.zeros(n, int)
    prev_h = prev_l = np.nan
    high_live = low_live = False
    last = 0
    for i in range(n):
        if i >= 2 * swing:
            k = i - swing
            if h[k] == np.max(h[k - swing : i + 1]):
                prev_h = h[k]
                high_live = True
            if l[k] == np.min(l[k - swing : i + 1]):
                prev_l = l[k]
                low_live = True
        if high_live and prev_h == prev_h and c[i] > prev_h:
            last = 1
            high_live = False
        if low_live and prev_l == prev_l and c[i] < prev_l:
            last = -1
            low_live = False
        side[i] = last
    return side


def htf_side_at(entry_open, entry_sec, htf_open, htf_side, htf_sec):
    # last higher timeframe candle that has closed by the entry bar close
    entry_close = entry_open + entry_sec
    htf_close = htf_open + htf_sec
    idx = np.searchsorted(htf_close, entry_close, side="right") - 1
    out = np.zeros(len(entry_open), int)
    ok = idx >= 0
    out[ok] = htf_side[idx[ok]]
    return out


def session_name(ts, entry_sec):
    # classify by the entry bar close, in New York time
    dt = pd.Timestamp(int(ts) + entry_sec, unit="s", tz="UTC").tz_convert("America/New_York")
    mins = dt.hour * 60 + dt.minute
    if mins >= 18 * 60 or mins < 3 * 60:
        return "asia"
    if 9 * 60 + 30 <= mins < 16 * 60:
        return "ny"
    return "other"


def session_vwap(df):
    h, l, c = df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float)
    v = df.v.fillna(0).to_numpy(float)
    hlc3 = (h + l + c) / 3.0
    vwap = np.full(len(c), np.nan)
    cv = cpv = 0.0
    prev = None
    for i in range(len(c)):
        dt = pd.Timestamp(int(df.t.iloc[i]), unit="s", tz="UTC").tz_convert("America/New_York")
        mins = dt.hour * 60 + dt.minute
        key = dt.date() if mins >= 18 * 60 else (dt - pd.Timedelta(days=1)).date()
        if key != prev:
            cv = cpv = 0.0
            prev = key
        vol = float(v[i]) if v[i] > 0 else 0.0
        cv += vol
        cpv += hlc3[i] * vol
        if cv > 0:
            vwap[i] = cpv / cv
    return vwap


def pivot_lows(low):
    n = len(low)
    out = []
    for i in range(PIVOT, n - PIVOT):
        left = low[i - PIVOT : i]
        right = low[i + 1 : i + PIVOT + 1]
        if low[i] <= left.min() and low[i] < right.min():
            out.append(i)
    return out


def pivot_highs(high):
    n = len(high)
    out = []
    for i in range(PIVOT, n - PIVOT):
        left = high[i - PIVOT : i]
        right = high[i + 1 : i + PIVOT + 1]
        if high[i] >= left.max() and high[i] > right.max():
            out.append(i)
    return out


def find_setups(df, htf_at_bar, entry_sec):
    h, l, c = df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float)
    t = df.t.to_numpy(int)
    n = len(c)
    setups = []

    def scan(side, pivots, extreme):
        prev = None
        for p in pivots:
            known = p + PIVOT
            if known >= n:
                continue
            is_ext = prev is not None and (
                (side == 1 and extreme[p] < extreme[prev]) or (side == -1 and extreme[p] > extreme[prev])
            )
            prev = p
            if not is_ext:
                continue
            if htf_at_bar[known] != side:
                continue
            z_hi = float(h[p])
            z_lo = float(l[p])
            brk = None
            dead = False
            for i in range(known + 1, n):
                if side == 1 and l[i] < z_lo:
                    dead = True
                    break
                if side == -1 and h[i] > z_hi:
                    dead = True
                    break
                if side == 1 and c[i] > z_hi:
                    brk = i
                    break
                if side == -1 and c[i] < z_lo:
                    brk = i
                    break
            if dead or brk is None:
                continue
            swing = float(h[brk] if side == 1 else l[brk])
            tapped = False
            entry = None
            for i in range(brk + 1, n):
                if side == 1 and l[i] < z_lo:
                    break
                if side == -1 and h[i] > z_hi:
                    break
                # entry needs a tap on an earlier bar, then a close through the swing known before this bar
                if tapped:
                    if side == 1 and c[i] > swing:
                        entry = i
                        break
                    if side == -1 and c[i] < swing:
                        entry = i
                        break
                if side == 1 and l[i] <= z_hi:
                    tapped = True
                if side == -1 and h[i] >= z_lo:
                    tapped = True
                if side == 1:
                    swing = max(swing, float(h[i]))
                else:
                    swing = min(swing, float(l[i]))
            if entry is None:
                continue
            if htf_at_bar[entry] != side:
                continue
            stop = z_lo if side == 1 else z_hi
            setups.append(
                dict(
                    side=side,
                    entry_i=entry,
                    t=int(t[entry]),
                    entry=float(c[entry]),
                    stop=float(stop),
                    sess=session_name(t[entry], entry_sec),
                )
            )

    scan(1, pivot_lows(l), l)
    scan(-1, pivot_highs(h), h)
    setups.sort(key=lambda s: (s["entry_i"], s["side"]))
    return setups


def walk(h, l, c, e9, setup, target_r=None, ema_exit=False):
    i0 = setup["entry_i"]
    side = setup["side"]
    entry = setup["entry"]
    stop = setup["stop"]
    risk = (entry - stop) * side
    if risk <= 0:
        return np.nan, i0
    target = None if target_r is None else entry + side * target_r * risk
    end = min(i0 + MAX_HOLD, len(c))
    for i in range(i0 + 1, end):
        if side == 1:
            if l[i] <= stop:
                return -1.0, i
            if target is not None and h[i] >= target:
                return float(target_r), i
            if ema_exit and c[i] < e9[i]:
                return (c[i] - entry) / risk, i
        else:
            if h[i] >= stop:
                return -1.0, i
            if target is not None and l[i] <= target:
                return float(target_r), i
            if ema_exit and c[i] > e9[i]:
                return (entry - c[i]) / risk, i
    last = end - 1
    return ((c[last] - entry) * side) / risk, last


def take_book(df, setups, e9, target_r=None, ema_exit=False, keep=None):
    h, l, c = df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float)
    rows = []
    busy_until = -1
    for s in setups:
        if s["entry_i"] <= busy_until:
            continue
        if keep is not None and not keep(s):
            continue
        r, exit_i = walk(h, l, c, e9, s, target_r=target_r, ema_exit=ema_exit)
        if not np.isfinite(r):
            continue
        rows.append((s["t"], float(r), s["sess"], s["side"]))
        busy_until = exit_i
    return rows


def stats(rows):
    r = np.array([x[1] for x in rows], float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n == 0:
        return "n=0"
    wins = r[r > 0]
    loss = r[r < 0]
    pf = wins.sum() / abs(loss.sum()) if len(loss) and loss.sum() != 0 else float("nan")
    return f"n={n} win={(r > 0).mean()*100:.1f}% R={r.mean():+.3f} pf={pf:.2f}"


def split_rows(rows):
    if not rows:
        return [], []
    times = np.array([x[0] for x in rows])
    cut = np.quantile(times, 0.6)
    train = [x for x in rows if x[0] <= cut]
    test = [x for x in rows if x[0] > cut]
    return train, test


def split_line(rows):
    train, test = split_rows(rows)
    return f"train {stats(train)} | test {stats(test)}"


def main():
    cache = {}
    lines = []
    lines.append("Tap and BOS study, non-repainting")
    lines.append("Pivot 4 left and 4 right. The pivot is usable only after the 4 right bars close.")
    lines.append("Higher timeframe structure uses swing length 7 and closed candles only.")
    lines.append("Stop is the far side of the pivot candle. A later bar that trades through the stop is -1R.")
    lines.append("If stop and target trade on the same bar, the stop is counted first.")
    lines.append("One trade at a time per market and timeframe pair.")
    lines.append("Win means R above 0. Train is the first 60 percent by time. Test is the last 40 percent.")
    lines.append("5m and 15m candles cover about 8 weeks. 1H candles cover about 2 years.")
    lines.append("Asia is 18:00 to 03:00 New York time. New York session is 09:30 to 16:00.")
    lines.append("VWAP resets at 18:00 New York time. SPX and NDX use their own Yahoo volume.")
    lines.append("This is a Python port on Yahoo candles, not a TradingView export.")
    lines.append("")

    combined = {}
    for name in MARKETS:
        for entry_tf, htf, label in PAIRS:
            print("run", name, label, flush=True)
            edf = base.frame_for(name, entry_tf, cache)
            hdf = base.frame_for(name, htf, cache)
            if len(edf) < 80 or len(hdf) < 30:
                continue
            esec = ENTRY_SEC[entry_tf]
            side = htf_side_at(
                edf.t.to_numpy(int),
                esec,
                hdf.t.to_numpy(int),
                structure_side(hdf),
                HTF_SEC[htf],
            )
            setups = find_setups(edf, side, esec)
            c = edf.c.to_numpy(float)
            e9 = pd.Series(c).ewm(span=9, adjust=False).mean().to_numpy()
            e20 = pd.Series(c).ewm(span=20, adjust=False).mean().to_numpy()
            e50 = pd.Series(c).ewm(span=50, adjust=False).mean().to_numpy()
            e200 = pd.Series(c).ewm(span=200, adjust=False).mean().to_numpy()
            vwap = session_vwap(edf)

            def trend_vwap(s, vwap=vwap):
                vw = vwap[s["entry_i"]]
                if vw != vw:
                    return False
                return (s["side"] == 1 and s["entry"] >= vw) or (s["side"] == -1 and s["entry"] <= vw)

            def trend_ema(s, ema):
                i = s["entry_i"]
                return (s["side"] == 1 and s["entry"] > ema[i]) or (s["side"] == -1 and s["entry"] < ema[i])

            books = {
                "1.5R": take_book(edf, setups, e9, target_r=1.5),
                "2R": take_book(edf, setups, e9, target_r=2.0),
                "3R": take_book(edf, setups, e9, target_r=3.0),
                "9 EMA": take_book(edf, setups, e9, ema_exit=True),
                "2R VWAP trend": take_book(edf, setups, e9, target_r=2.0, keep=trend_vwap),
                "2R 20 EMA trend": take_book(edf, setups, e9, target_r=2.0, keep=lambda s: trend_ema(s, e20)),
                "2R 50 EMA trend": take_book(edf, setups, e9, target_r=2.0, keep=lambda s: trend_ema(s, e50)),
                "2R 200 EMA trend": take_book(edf, setups, e9, target_r=2.0, keep=lambda s: trend_ema(s, e200)),
            }
            base_2r = books["2R"]
            lines.append(f"{name} | {label} | raw setups {len(setups)} | 2R trades {len(base_2r)}")
            for bk, rows in books.items():
                lines.append(f"  {bk}: {split_line(rows)}")
            for sk in ("asia", "ny", "other"):
                lines.append(f"  2R {sk}: {split_line([x for x in base_2r if x[2] == sk])}")
            key = label
            combined.setdefault(key, {})
            for bk, rows in books.items():
                train, test = split_rows(rows)
                combined[key].setdefault(bk, {"train": [], "test": []})
                combined[key][bk]["train"].extend(train)
                combined[key][bk]["test"].extend(test)
            for sk in ("asia", "ny"):
                rows = [x for x in base_2r if x[2] == sk]
                train, test = split_rows(rows)
                bk = f"2R {sk}"
                combined[key].setdefault(bk, {"train": [], "test": []})
                combined[key][bk]["train"].extend(train)
                combined[key][bk]["test"].extend(test)

    lines.append("")
    lines.append("Combined, all five markets")
    lines.append("Each market is split on its own clock, then train trades are pooled and test trades are pooled.")
    for label, books in combined.items():
        lines.append(label)
        for bk, parts in books.items():
            lines.append(f"  {bk}: train {stats(parts['train'])} | test {stats(parts['test'])}")

    lines.append("")
    lines.append("Reading")
    lines.append("  The video rule is a 1.5R target. On the longest sample, 1H entry with Daily structure,")
    lines.append("  that book is train n=139 win=48.9% R=+0.196 and test n=94 win=45.7% R=+0.114.")
    lines.append("  The same pair at 2R is train n=122 win=46.7% R=+0.345 and test n=83 win=42.2% R=+0.196.")
    lines.append("  At 3R it is train n=108 win=38.9% R=+0.341 and test n=72 win=34.7% R=+0.168.")
    lines.append("  None of those books reaches a 60% win rate.")
    lines.append("  1H entry with 4H structure is weaker out of sample: 2R train R=+0.264 over 118, test R=+0.005 over 78.")
    lines.append("  5m books lose on train. Their test gains are small or mixed, and the 5m sample is only about 8 weeks.")
    lines.append("  15m with 4H structure is positive on both sides at 2R, train R=+0.256 over 43 and test R=+0.173 over 30,")
    lines.append("  but that test sample is only 30 trades from about 8 weeks.")
    lines.append("  Asia on 1H Daily 2R is train R=+0.260 over 29 and test R=-0.053 over 19.")
    lines.append("  New York on that same book is train R=+0.269 over 58 and test R=+0.238 over 37.")
    lines.append("  VWAP trend on 1H Daily 2R is train R=+0.257 over 114 and test R=+0.227 over 76.")
    lines.append("  That is a small test improvement over plain 2R, and win rate stays near 43%.")
    lines.append("  The 20, 50, and 200 EMA filters did not improve both train and test R on that book.")
    lines.append("  Jay S&D 1H GO, 2:1 floor, 9 EMA exit, all five markets: train R=+0.047 over 391, test R=+0.431 over 260.")
    lines.append("  Jay S&D VWAP trend on that same GO book: train R=+0.418 over 165, test R=+0.683 over 110.")
    lines.append("  This tap and BOS book does not beat Jay S&D out of sample. jay_sd.pine was not changed.")
    lines.append("  A later chart mode would need Jay's go-ahead. These results do not support adding one now.")
    text = "\n".join(lines) + "\n"
    path = os.path.join(HERE, "domisliifee_tiktok_report.txt")
    with open(path, "w") as f:
        f.write(text)
    print(text)
    print("wrote", path)


if __name__ == "__main__":
    main()
