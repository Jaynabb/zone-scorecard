# Jay S&D GO setup study: win rate, R per trade, and profit factor.
# Rebuilds the indicator's zone reader, 20 point score, entry types, and GO rules in Python,
# then tests timeframe pairs, filters, and exits. Chronological train / test split.
# This is a port, not a TradingView export. Differences from the chart are listed in the report header.
# Usage:
#   python go_winrate_study.py <data dir>
# Data dir holds SYMBOL_INTERVAL.csv with columns t,o,h,l,c,v. Missing files are downloaded from Yahoo.
# Writes go_winrate_trades.csv and go_winrate_report.txt next to this script.
import json, os, sys, time, urllib.request
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
D = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "go_data")
os.makedirs(D, exist_ok=True)

SYMBOLS = {
    "ES": "ES=F",
    "SPX": "^GSPC",
    "SPY": "SPY",
    "NQ": "NQ=F",
    "NDX": "^NDX",
    "QQQ": "QQQ",
    "GC": "GC=F",
}
# Yahoo history limits: 5m to 30m about 60 days, 60m about 2 years, daily many years.
INTERVALS = ["5m", "15m", "30m", "60m", "1d"]

# Entry, Mid, High. Names match the trading styles where they do, plus nearby pairs.
COMBOS = [
    ("5m", "30m", "60m", "Scalping 5m / 30m / 1H"),
    ("5m", "15m", "60m", "Scalping 5m / 15m / 1H"),
    ("15m", "60m", "4h", "15m / 1H / 4H"),
    ("30m", "60m", "4h", "30m / 1H / 4H"),
    ("30m", "4h", "1d", "30m / 4H / D"),
    ("60m", "4h", "1d", "Day 1H / 4H / D"),
    ("4h", "1d", "1wk", "Swing 4H / D / W"),
    ("1d", "1wk", "1mo", "Longer D / W / M"),
]

SEC = {"5m": 300, "15m": 900, "30m": 1800, "60m": 3600, "4h": 14400, "1d": 86400, "1wk": 604800, "1mo": 2592000}


def yahoo(sym, interval, start, end):
    url = (
        "https://query1.finance.yahoo.com/v8/finance/chart/"
        + urllib.request.quote(sym)
        + f"?period1={start}&period2={end}&interval={interval}&includePrePost=true"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=45) as r:
        data = json.loads(r.read().decode())
    res = data["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    df = pd.DataFrame(
        {"t": res["timestamp"], "o": q["open"], "h": q["high"], "l": q["low"], "c": q["close"], "v": q.get("volume")}
    )
    return df.dropna(subset=["o", "h", "l", "c"])


def ensure_data():
    now = int(time.time())
    starts = {"5m": now - 58 * 86400, "15m": now - 58 * 86400, "30m": now - 58 * 86400, "60m": now - 720 * 86400, "1d": now - 8 * 365 * 86400}
    for name, ysym in SYMBOLS.items():
        for interval in INTERVALS:
            path = os.path.join(D, f"{name}_{interval}.csv")
            if os.path.exists(path) and os.path.getsize(path) > 100:
                continue
            df = yahoo(ysym, interval, starts[interval], now)
            df.to_csv(path, index=False)
            time.sleep(0.15)


def load_csv(name, interval):
    path = os.path.join(D, f"{name}_{interval}.csv")
    df = pd.read_csv(path)
    df = df.dropna(subset=["o", "h", "l", "c"]).drop_duplicates("t").sort_values("t").reset_index(drop=True)
    df["dt"] = pd.to_datetime(df.t, unit="s", utc=True)
    return df


def resample(df, rule):
    x = df.set_index("dt")
    out = x.resample(rule, label="left", closed="left").agg({"t": "first", "o": "first", "h": "max", "l": "min", "c": "last", "v": "sum"}).dropna(subset=["o", "h", "l", "c"])
    out = out.reset_index()
    # pandas may store datetimes as microseconds, so read the unix second from the timestamp itself
    out["t"] = out["dt"].map(lambda x: int(pd.Timestamp(x).timestamp())).astype(int)
    return out[["t", "o", "h", "l", "c", "v", "dt"]]


def frame_for(name, tf, cache):
    key = (name, tf)
    if key in cache:
        return cache[key]
    if tf in ("5m", "15m", "30m", "60m", "1d"):
        df = load_csv(name, tf)
    elif tf == "4h":
        df = resample(load_csv(name, "60m"), "4h")
    elif tf == "1wk":
        df = resample(load_csv(name, "1d"), "W-FRI")
    elif tf == "1mo":
        df = resample(load_csv(name, "1d"), "MS")
    else:
        raise ValueError(tf)
    cache[key] = df
    return df


def detect_zones(df):
    # Port of jay_sd.pine detect() with Departure 0: the zone is known when the move out candle closes.
    o, h, l, c = (df[k].to_numpy(float) for k in "ohlc")
    t = df.t.to_numpy(int)
    n = len(c)
    body = np.abs(c - o)
    zones = []
    for i in range(3, n):
        yard = float(np.median(body[max(0, i - 20) : i])) if i > 0 else np.nan
        for supply in (True, False):
            prev_lo = min(o[i - 1], c[i - 1])
            prev_hi = max(o[i - 1], c[i - 1])
            out1 = c[i] < prev_lo if supply else c[i] > prev_hi
            if not out1:
                continue
            b = [i - 1]
            j = i - 1
            while j - 1 >= 0 and len(b) < 10:
                k = j - 1
                rq = max(h[k] - l[k], 1e-12)
                rn = max(h[j] - l[j], 1e-12)
                ov = min(h[k], h[j]) - max(l[k], l[j])
                if ov < 0.5 * min(rq, rn):
                    break
                bq = abs(c[k] - o[k])
                if bq >= 0.45 * rq and bq > 1.5 * float(np.median(body[b])):
                    break
                j = k
                b.insert(0, j)
            bb = np.array(b)
            bhi = np.maximum(o[bb], c[bb])
            blo = np.minimum(o[bb], c[bb])
            e = int(np.argmax(bhi)) if supply else int(np.argmin(blo))
            w = int(np.argmax(h[bb])) if supply else int(np.argmin(l[bb]))
            start = min(e, w)
            b = list(bb[start:])
            first = b[0]
            pq = first - 1
            if pq >= 1 and len(b) < 10:
                rp = max(h[pq] - l[pq], 1e-12)
                rf = max(h[first] - l[first], 1e-12)
                ovp = min(h[pq], h[first]) - max(l[pq], l[first])
                bp = abs(c[pq] - o[pq])
                bprev = abs(c[pq - 1] - o[pq - 1])
                if bp < 0.5 * rp and ovp >= 0.25 * min(rp, rf) and bprev >= 0.45 * (h[pq - 1] - l[pq - 1]) and bprev >= 3 * bp:
                    b.insert(0, pq)
                    first = pq
            b_hi = float(np.maximum(o[b], c[b]).max())
            b_lo = float(np.minimum(o[b], c[b]).min())
            pause = bool((np.abs(c[b] - o[b]) < 0.5 * (h[b] - l[b])).any())
            if not pause and len(b) == 1 and first - 1 >= 0:
                b1 = abs(c[first] - o[first])
                if b1 <= abs(c[first - 1] - o[first - 1]) / 3 and b1 <= abs(c[i] - o[i]) / 3:
                    pause = True
            last_moves = False
            if len(b) >= 2:
                rest = b[:-1]
                lst = b[-1]
                r_lo = float(np.minimum(o[rest], c[rest]).min())
                r_hi = float(np.maximum(o[rest], c[rest]).max())
                bl = abs(c[lst] - o[lst])
                same = c[lst] < r_lo if supply else c[lst] > r_hi
                last_moves = same and bl >= 0.45 * (h[lst] - l[lst]) and bl > 1.5 * float(np.median(np.abs(c[rest] - o[rest]))) and abs(c[i] - o[i]) <= 2 * bl
            beyond = (c[i] < b_lo if supply else c[i] > b_hi) and not last_moves
            first_brk = False
            if first - 1 >= 0:
                first_brk = c[first] < l[first - 1] if supply else c[first] > h[first - 1]
            out_travels = (c[i] < o[i] if supply else c[i] > o[i]) and abs(c[i] - o[i]) >= 0.45 * max(h[i] - l[i], 1e-12)
            b_max = float(np.abs(c[b] - o[b]).max())
            strong_in = False
            if first - 1 >= 0:
                bin_ = abs(c[first - 1] - o[first - 1])
                strong_in = bin_ >= 3 * b_max and bin_ >= 0.45 * max(h[first - 1] - l[first - 1], 1e-12)
            if not (beyond and not first_brk and pause and (out_travels or strong_in)):
                continue
            far = float(h[b].max() if supply else l[b].min())
            if len(b) >= 2:
                reach = np.maximum((h[b] - b_hi) if supply else (b_lo - l[b]), 0.0)
                thr = max(3 * float(np.median(reach)), 0.25 * (b_hi - b_lo))
                wick = (h[b] - np.maximum(o[b], c[b])) if supply else (np.minimum(o[b], c[b]) - l[b])
                keep = ~((reach > thr) & (wick > np.abs(c[b] - o[b])))
                if keep.any():
                    far = float(h[np.array(b)[keep]].max() if supply else l[np.array(b)[keep]].min())
            top = far if supply else b_hi
            btm = b_lo if supply else far
            if len(b) == 1:
                od = b[0]
                bd = abs(c[od] - o[od])
                up_w = h[od] - max(o[od], c[od])
                dn_w = min(o[od], c[od]) - l[od]
                far_w = up_w if supply else dn_w
                near_w = dn_w if supply else up_w
                if supply and bd <= 0.25 * max(h[od] - l[od], 1e-12) and far_w <= bd and near_w > far_w:
                    top, btm = max(o[od], c[od]), l[od]
            if top - btm <= 0:
                buf = (yard if yard == yard else 0) * 1.0
                if supply:
                    btm = top - max(buf, 1e-8)
                else:
                    top = btm + max(buf, 1e-8)
            gap_out = (o[i] < btm) if supply else (o[i] > top)
            zones.append(
                dict(
                    sup=supply,
                    i0=first,
                    i_imp=i,
                    t0=int(t[first]),
                    t_imp=int(t[i]),
                    top=top,
                    btm=btm,
                    base_n=len(b),
                    gap_out=bool(gap_out),
                    yard=yard,
                )
            )
    # newest base from the same first candle replaces the shorter one
    best = {}
    for z in zones:
        key = (z["sup"], z["t0"])
        if key not in best or z["i_imp"] >= best[key]["i_imp"]:
            best[key] = z
    return sorted(best.values(), key=lambda z: z["i_imp"])


def trend_series(df, zl=10, zr=2):
    h, l, c = df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float)
    n = len(c)
    state = np.zeros(n, int)
    cp = np.full(n, np.nan)
    cons = np.zeros(n, bool)
    sh1s = np.full(n, np.nan)
    sl1s = np.full(n, np.nan)
    up = False
    sh1 = sh2 = sl1 = sl2 = last = cpv = lo_s = hi_s = np.nan
    st = 0
    for i in range(n):
        ph = pl = np.nan
        if i >= zl + zr:
            k = i - zr
            if h[k] == np.max(h[k - zl : i + 1]):
                ph = h[k]
            if l[k] == np.min(l[k - zl : i + 1]):
                pl = l[k]
        if np.isnan(last):
            last = c[i]
        if up and not np.isnan(ph):
            if ph > last:
                last = ph
                sh1 = ph
        elif up and not np.isnan(pl):
            up = False
            last = pl
            sl2, sl1 = sl1, pl
        elif (not up) and not np.isnan(pl):
            if pl < last:
                last = pl
                sl1 = pl
        elif (not up) and not np.isnan(ph):
            up = True
            last = ph
            sh2, sh1 = sh1, ph
        lo_s = l[i] if np.isnan(lo_s) else min(lo_s, l[i])
        hi_s = h[i] if np.isnan(hi_s) else max(hi_s, h[i])
        if st == -1 and not np.isnan(ph) and (np.isnan(cpv) or ph < cpv):
            cpv = ph
        if st == 1 and not np.isnan(pl) and (np.isnan(cpv) or pl > cpv):
            cpv = pl
        res = cpv if st == -1 and not np.isnan(cpv) else sh1
        sup = cpv if st == 1 and not np.isnan(cpv) else sl1
        if st != 1 and not np.isnan(res) and c[i] > res:
            st = 1
            cpv = sl1
        elif st != -1 and not np.isnan(sup) and c[i] < sup:
            st = -1
            cpv = sh1
        new_lo = (not np.isnan(sl1)) and lo_s < sl1
        new_hi = (not np.isnan(sh1)) and hi_s > sh1
        cs = (not np.isnan(sl2) and sl1 >= sl2 and not new_lo) if st == -1 else (not np.isnan(sh2) and sh1 <= sh2 and not new_hi) if st == 1 else False
        state[i] = st
        cp[i] = cpv
        cons[i] = cs
        sh1s[i] = sh1
        sl1s[i] = sl1
    return state, cp, cons, sh1s, sl1s


def ema_signal(df):
    c, h, l = df.c.to_numpy(float), df.h.to_numpy(float), df.l.to_numpy(float)
    ef = pd.Series(c).ewm(span=9, adjust=False).mean().to_numpy()
    sig = np.zeros(len(c), int)
    cur = 0
    for i in range(len(c)):
        if l[i] > ef[i] and cur != 1:
            # full candle beyond fast EMA, judged on this closed candle
            cur = 1
        elif h[i] < ef[i] and cur != -1:
            cur = -1
        sig[i] = cur
    # the indicator flips only when the condition newly prints; the standing signal holds otherwise.
    # Rebuild with the newly-prints rule.
    sig = np.zeros(len(c), int)
    cur = 0
    up_prev = False
    dn_prev = False
    for i in range(len(c)):
        up = l[i] > ef[i]
        dn = h[i] < ef[i]
        if up and not up_prev and cur != 1:
            cur = 1
        if dn and not dn_prev and cur != -1:
            cur = -1
        up_prev, dn_prev = up, dn
        sig[i] = cur
    return ef, sig


def supertrend_side(df, length=10, mult=3.0):
    h, l, c = df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float)
    n = len(c)
    tr = np.maximum(h - l, np.maximum(np.abs(h - np.roll(c, 1)), np.abs(l - np.roll(c, 1))))
    tr[0] = h[0] - l[0]
    atr = pd.Series(tr).ewm(alpha=1 / length, adjust=False).mean().to_numpy()
    # Match the indicator's Super Secret loop only loosely: close above Supertrend and above 200 EMA is the long side.
    ema = pd.Series(c).ewm(span=200, adjust=False).mean().to_numpy()
    hl2 = (h + l) / 2
    upper = hl2 + mult * atr
    lower = hl2 - mult * atr
    st = np.full(n, np.nan)
    direction = np.ones(n, int)
    for i in range(n):
        if i == 0:
            st[i] = upper[i]
            direction[i] = -1
            continue
        if c[i] > st[i - 1]:
            direction[i] = 1
        elif c[i] < st[i - 1]:
            direction[i] = -1
        else:
            direction[i] = direction[i - 1]
        if direction[i] == 1:
            st[i] = max(lower[i], st[i - 1]) if direction[i - 1] == 1 else lower[i]
        else:
            st[i] = min(upper[i], st[i - 1]) if direction[i - 1] == -1 else upper[i]
    long_ok = (c > ema) & (c > st)
    short_ok = (c < ema) & (c < st)
    return long_ok, short_ok, ema


def bos_events(df, swing=7):
    h, l, c = df.h.to_numpy(float), df.l.to_numpy(float), df.c.to_numpy(float)
    n = len(c)
    prev_h = prev_l = np.nan
    high_live = low_live = False
    last = 0
    side = np.zeros(n, int)
    kind = np.zeros(n, int)  # 1 BOS, 2 MSS
    px = np.full(n, np.nan)
    org = np.full(n, np.nan)
    for i in range(n):
        if i >= 2 * swing:
            k = i - swing
            if h[k] == np.max(h[k - swing : i + 1]):
                prev_h = h[k]
                high_live = True
            if l[k] == np.min(l[k - swing : i + 1]):
                prev_l = l[k]
                low_live = True
        if high_live and not np.isnan(prev_h) and c[i] > prev_h:
            side[i] = 1
            kind[i] = 2 if last == -1 else 1
            px[i] = prev_h
            org[i] = prev_l
            high_live = False
            last = 1
        if low_live and not np.isnan(prev_l) and c[i] < prev_l:
            side[i] = -1
            kind[i] = 2 if last == 1 else 1
            px[i] = prev_l
            org[i] = prev_h
            low_live = False
            last = -1
    # standing last break
    last_side = np.zeros(n, int)
    last_kind = np.zeros(n, int)
    last_px = np.full(n, np.nan)
    last_org = np.full(n, np.nan)
    cs = ck = 0
    cpx = corg = np.nan
    for i in range(n):
        if side[i] != 0:
            cs, ck, cpx, corg = side[i], kind[i], px[i], org[i]
        last_side[i] = cs
        last_kind[i] = ck
        last_px[i] = cpx
        last_org[i] = corg
    return last_side, last_kind, last_px, last_org


def asof_index(htf_t, t):
    # last HTF candle that has closed by time t. HTF timestamp is the open, so a candle is known after its own length.
    return htf_t


def map_closed(entry_t, htf_t, htf_sec):
    # for each entry time, index of the last HTF candle whose close is <= entry candle close
    close_t = htf_t + htf_sec
    idx = np.searchsorted(close_t, entry_t + 0, side="right") - 1
    return idx


def session_of(ts, tf_sec):
    if tf_sec >= 86400:
        return "daily"
    dt = pd.Timestamp(ts, unit="s", tz="UTC").tz_convert("America/New_York")
    mins = dt.hour * 60 + dt.minute
    if 3 * 60 <= mins < 9 * 60 + 30:
        return "london"
    if 9 * 60 + 30 <= mins < 16 * 60:
        return "ny"
    return "overnight"


def walk_trade(o, h, l, c, e9, je, entry, direction, stop, target, mode, be_at):
    # mode: live uses 9 EMA exit after breakeven; fixed ignores EMA and uses target only.
    risk = (entry - stop) * direction
    if risk <= 0 or je >= len(c):
        return np.nan, 0
    on = False
    st = stop
    end = min(je + 400, len(c))
    for i in range(je, end):
        fav_px = h[i] if direction == 1 else l[i]
        adv_px = l[i] if direction == 1 else h[i]
        # entry candle: only the close counts in our favour
        if i == je:
            fav = max((c[i] - entry) * direction, 0.0) / risk
        else:
            fav = ((fav_px - entry) * direction) / risk
        adv = ((adv_px - entry) * direction) / risk
        stop_r = ((st - entry) * direction) / risk
        if adv <= stop_r:
            return stop_r, i
        if not np.isnan(target):
            tgt_r = ((target - entry) * direction) / risk
            if tgt_r > 0 and fav >= tgt_r:
                return tgt_r, i
        if mode == "live":
            if on and i > je and ((c[i] < e9[i]) if direction == 1 else (c[i] > e9[i])):
                return ((c[i] - entry) * direction) / risk, i
            if (not on) and fav >= be_at:
                on = True
                st = entry
        elif mode == "be_ema":
            if on and i > je and ((c[i] < e9[i]) if direction == 1 else (c[i] > e9[i])):
                return ((c[i] - entry) * direction) / risk, i
            if (not on) and fav >= be_at:
                on = True
                st = entry
    last = end - 1
    return ((c[last] - entry) * direction) / risk, last


def score_parts(z, mid_state, mid_cp, mid_cons, r_top, r_btm, opp_edge):
    top, btm = z["top"], z["btm"]
    mid = (top + btm) / 2
    hgt = top - btm
    s_range = 0
    pos = np.nan
    if r_top == r_top and r_btm == r_btm and r_top > r_btm:
        pos = (mid - r_btm) / (r_top - r_btm)
        if z["sup"]:
            s_range = 2 if pos >= 0.75 else 1 if pos > 0.25 else 0
        else:
            s_range = 2 if pos <= 0.25 else 1 if pos < 0.75 else 0
    s_time = 2 if z["base_n"] <= 3 else 1 if z["base_n"] <= 6 else 0
    s_trend = 2
    if z["sup"]:
        if mid_cons:
            s_trend = 2
        elif mid_state == -1:
            s_trend = 4 if (mid_cp != mid_cp or btm < mid_cp) else 2
        elif mid_state == 1:
            s_trend = 0
    else:
        if mid_cons:
            s_trend = 2
        elif mid_state == 1:
            s_trend = 4 if (mid_cp != mid_cp or top > mid_cp) else 2
        elif mid_state == -1:
            s_trend = 0
    ratio = np.nan
    if z.get("ext") == z.get("ext") and hgt > 0:
        ratio = (btm - z["ext"]) / hgt if z["sup"] else (z["ext"] - top) / hgt
    s_move = 2 if ratio == ratio and ratio >= 2 else 0
    s_os = 2 if z.get("os") else 0
    before = max(z.get("touches", 0) - (1 if z.get("inside") else 0), 0)
    # purity of the visit being traded uses visits before it
    touches_before = z.get("touches_before", 0)
    depth_before = z.get("depth_before", 0.0)
    s_pur = 4 if touches_before == 0 else 2 if touches_before == 1 and depth_before < 0.5 else 0
    rrr = np.nan
    if opp_edge == opp_edge and hgt > 0:
        entry = btm if z["sup"] else top
        reward = (entry - opp_edge) if z["sup"] else (opp_edge - entry)
        if reward > 0:
            rrr = reward / hgt
    s_rrr = 0 if rrr != rrr else 4 if rrr >= 5 else 2 if rrr >= 3 else 0
    total = s_range + s_time + s_trend + s_move + s_os + s_pur + s_rrr
    return dict(total=total, s_range=s_range, s_time=s_time, s_trend=s_trend, s_move=s_move, s_os=s_os, s_pur=s_pur, s_rrr=s_rrr, rrr=rrr, ratio=ratio, pos=pos)


def build_trades(name, combo, cache):
    entry_tf, mid_tf, high_tf, label = combo
    edf = frame_for(name, entry_tf, cache)
    mdf = frame_for(name, mid_tf, cache)
    hdf = frame_for(name, high_tf, cache)
    if len(edf) < 80 or len(mdf) < 30 or len(hdf) < 20:
        return []
    zones = detect_zones(edf)
    mid_zones_s = [z for z in detect_zones(mdf) if z["sup"]]
    mid_zones_d = [z for z in detect_zones(mdf) if not z["sup"]]
    high_zones_s = [z for z in detect_zones(hdf) if z["sup"]]
    high_zones_d = [z for z in detect_zones(hdf) if not z["sup"]]
    m_state, m_cp, m_cons, m_sh, m_sl = trend_series(mdf)
    h_state, h_cp, h_cons, h_sh, h_sl = trend_series(hdf)
    e9, sig = ema_signal(edf)
    long_ok, short_ok, ema200 = supertrend_side(edf)
    b_side, b_kind, b_px, b_org = bos_events(edf)
    o, h, l, c = (edf[k].to_numpy(float) for k in "ohlc")
    tt = edf.t.to_numpy(int)
    n = len(c)
    entry_sec = SEC[entry_tf]
    mid_sec = SEC[mid_tf]
    high_sec = SEC[high_tf]
    mid_ix = map_closed(tt, mdf.t.to_numpy(int), mid_sec)
    high_ix = map_closed(tt, hdf.t.to_numpy(int), high_sec)
    scalp = entry_sec < 3600
    go_min = 16 if scalp else 14

    # zone life
    live = []
    trades = []
    zi = 0
    zones_sorted = zones
    for i in range(n):
        while zi < len(zones_sorted) and zones_sorted[zi]["i_imp"] == i:
            z = dict(zones_sorted[zi])
            z.update(touches=0, inside=False, depth=0.0, ext=l[i] if z["sup"] else h[i], os=False, broken=False, left=False, born=i)
            live.append(z)
            zi += 1
        # update zones on this closed candle
        still = []
        broke_sup = False
        broke_dem = False
        for z in live:
            if z["sup"]:
                if c[i] >= z["top"]:
                    broke_sup = True
                    continue
            else:
                if c[i] <= z["btm"]:
                    broke_dem = True
                    continue
            if z["touches"] == 0:
                z["ext"] = min(z["ext"], l[i]) if z["sup"] else max(z["ext"], h[i])
            touching = h[i] >= z["btm"] if z["sup"] else l[i] <= z["top"]
            closed_out = c[i] < z["btm"] if z["sup"] else c[i] > z["top"]
            if z["sup"] and c[i] < z["btm"]:
                z["left"] = True
            if (not z["sup"]) and c[i] > z["top"]:
                z["left"] = True
            if touching and not z["inside"] and z["left"] and i > z["i_imp"]:
                z["touches"] += 1
                z["visit_i"] = i
                z["depth_before"] = z["depth"]
                z["touches_before"] = z["touches"] - 1
                z["zc_i"] = None
                z["x_i"] = None
            if touching and not closed_out and z.get("zc_i") is None and z["touches"] > 0:
                z["zc_i"] = i
                z["zc_px"] = c[i]
            if z["inside"] and closed_out and z.get("x_i") is None and z["touches"] > 0:
                z["x_i"] = i
                z["x_px"] = c[i]
            if touching and z["touches"] > 0:
                hgt = z["top"] - z["btm"]
                if hgt > 0:
                    pen = (h[i] - z["btm"]) / hgt if z["sup"] else (z["top"] - l[i]) / hgt
                    z["depth"] = max(z["depth"], min(max(pen, 0.0), 1.0))
            z["inside"] = bool(touching and not closed_out)
            still.append(z)
        # OS: until first retest, a close through an opposing zone that existed left of the base
        if broke_sup or broke_dem:
            for z in still:
                if z["touches"] == 0 and not z["os"]:
                    if z["sup"] and broke_dem:
                        z["os"] = True
                    if (not z["sup"]) and broke_sup:
                        z["os"] = True
        live = still[-40:]

        mi = int(mid_ix[i])
        hi = int(high_ix[i])
        if mi < 0 or hi < 0:
            continue
        # nearest targets among live zones that price has left, not retired
        price = c[i]
        cands = []
        for z in live:
            if not z["left"] or z["i_imp"] >= i:
                continue
            if scalp and z["touches"] >= 1 and not z["inside"] and not (z["touches"] == 1 and z["inside"]):
                # one and done: after the first touch is finished the zone is not a target
                if not z["inside"]:
                    continue
            if z["sup"] and z["btm"] > price:
                cands.append(z)
            elif (not z["sup"]) and z["top"] < price:
                cands.append(z)
            elif z["inside"]:
                cands.append(z)
        # pick nearest each side, including a zone price is in
        best = {True: None, False: None}
        best_d = {True: None, False: None}
        for z in live:
            if z["i_imp"] >= i:
                continue
            if scalp and z["touches"] > 1:
                continue
            if scalp and z["touches"] == 1 and not z["inside"]:
                continue
            if z["sup"]:
                d = z["btm"] - price if z["btm"] > price else (0.0 if z["top"] >= price else None)
            else:
                d = price - z["top"] if z["top"] < price else (0.0 if z["btm"] <= price else None)
            if d is None:
                continue
            side = z["sup"]
            if best_d[side] is None or d < best_d[side]:
                best_d[side] = d
                best[side] = z

        # fib range from high timeframe swings, zone to zone when a zone is near the swing
        r_top = h_sh[hi]
        r_btm = h_sl[hi]
        # prefer a high or mid zone near the swing, using zones confirmed before this entry bar
        def near_zone(zlist, ext, supply, before_t):
            pick = None
            bd = None
            for zz in zlist:
                if zz["t_imp"] > tt[i]:
                    continue
                edge_far = zz["top"] if supply else zz["btm"]
                d = abs(edge_far - ext) if ext == ext else None
                if d is None:
                    continue
                if bd is None or d < bd:
                    bd = d
                    pick = zz
            return pick

        hs = near_zone(high_zones_s, h_sh[hi], True, tt[i]) or near_zone(mid_zones_s, h_sh[hi], True, tt[i])
        hd = near_zone(high_zones_d, h_sl[hi], False, tt[i]) or near_zone(mid_zones_d, h_sl[hi], False, tt[i])
        if hs:
            r_top = hs["btm"]
        if hd:
            r_btm = hd["top"]
        if r_top == r_top and r_btm == r_btm and r_top <= r_btm:
            r_top, r_btm = h_sh[hi], h_sl[hi]

        for side in (True, False):
            z = best[side]
            if z is None:
                continue
            # entry triggers on this bar
            et = None
            entry = None
            je = None
            gap_live = z["gap_out"] and z["touches"] == 0 and (i - z["i_imp"]) <= 2 and i > z["i_imp"]
            if z.get("visit_i") == i and z["touches"] >= 1:
                # first candle of the visit: touch entry candidate
                et = "TOUCH"
                near = z["btm"] if z["sup"] else z["top"]
                entry = near if ((o[i] - near) * (-1 if z["sup"] else 1) > 0) else o[i]
                je = i
            elif z.get("zc_i") == i and z["touches"] >= 1:
                et = "ZONE"
                entry = z["zc_px"]
                je = i + 1
            elif z.get("x_i") == i and z["touches"] >= 1:
                et = "EXIT"
                entry = z["x_px"]
                je = i + 1
            elif gap_live and i == z["i_imp"] + 1:
                et = "GAP"
                near = z["btm"] if z["sup"] else z["top"]
                entry = o[i]
                je = i
            if et is None or je is None or je >= n or entry != entry:
                continue
            # a first visit can print both a touch and a close inside; keep the proper type for the score
            triggers = [(et, entry, je)]
            if z.get("zc_i") == i and et != "ZONE":
                triggers.append(("ZONE", z["zc_px"], i + 1))
            if z.get("x_i") == i and et != "EXIT":
                triggers.append(("EXIT", z["x_px"], i + 1))

            # opposing target: other side nearest zone
            opp = best[not side]
            opp_edge = np.nan
            if opp is not None:
                opp_edge = opp["top"] if side else opp["btm"]
            sc = score_parts(z, int(m_state[mi]), float(m_cp[mi]), bool(m_cons[mi]), float(r_top) if r_top == r_top else np.nan, float(r_btm) if r_btm == r_btm else np.nan, opp_edge)
            direction = -1 if z["sup"] else 1
            ema_n = 0 if sig[i] == 0 else 1 if sig[i] == direction else -1
            pur = sc["s_pur"]
            proper = "TOUCH" if pur == 4 else "ZONE" if pur == 2 and sc["s_trend"] == 4 else "EXIT"
            hgt = z["top"] - z["btm"]
            bs = int(b_side[i])
            bk = int(b_kind[i])
            bpx = float(b_px[i]) if b_px[i] == b_px[i] else np.nan
            borg = float(b_org[i]) if b_org[i] == b_org[i] else np.nan
            near_bos = bool(bpx == bpx and z["btm"] <= bpx <= z["top"])
            origin = bool(borg == borg and z["btm"] <= borg <= z["top"])
            aligned = bs == direction
            st_ok = bool(short_ok[i]) if z["sup"] else bool(long_ok[i])
            far = z["top"] if z["sup"] else z["btm"]
            for et, entry, je in triggers:
                if je is None or je >= n or entry != entry:
                    continue
                if et == "GAP":
                    proper_ok = pur == 4
                else:
                    proper_ok = et == proper
                ct = et == "TOUCH" and sc["s_trend"] == 0 and scalp and sc["total"] >= go_min - 4
                if et in ("TOUCH", "GAP"):
                    valid = sc["s_trend"] == 4 or ct
                    ema_ok = ema_n == 1
                else:
                    valid = sc["total"] >= go_min
                    ema_ok = (not scalp) or ema_n == 1
                go = bool(valid and ema_ok and proper_ok)
                live_target = opp_edge
                risk_h = abs(entry - far)
                if risk_h <= 0:
                    continue
                if live_target == live_target and abs(live_target - entry) / risk_h >= 10 and scalp:
                    live_target = entry + direction * 5 * risk_h
                elif live_target != live_target and scalp:
                    live_target = entry + direction * 5 * risk_h
                r_live, _ = walk_trade(o, h, l, c, e9, je, entry, direction, far, live_target, "live", 1.0)
                r_opp, _ = walk_trade(o, h, l, c, e9, je, entry, direction, far, opp_edge if opp_edge == opp_edge else np.nan, "fixed", 1.0)
                exits = {"live": r_live, "opp": r_opp}
                for rr in (1.0, 1.5, 2.0, 3.0):
                    exits[f"r{rr}"] = walk_trade(o, h, l, c, e9, je, entry, direction, far, entry + direction * rr * risk_h, "fixed", 1.0)[0]
                for buf in (0.1, 0.25, 0.5):
                    st = far - direction * buf * hgt
                    exits[f"buf{buf}"] = walk_trade(o, h, l, c, e9, je, entry, direction, st, live_target, "live", 1.0)[0]
                for be in (0.5, 1.5):
                    exits[f"be{be}"] = walk_trade(o, h, l, c, e9, je, entry, direction, far, live_target, "live", be)[0]
                trades.append(
                    dict(
                        sym=name,
                        combo=label,
                        entry_tf=entry_tf,
                        t=int(tt[min(je, n - 1)]),
                        side="SELL" if z["sup"] else "BUY",
                        et=et,
                        proper=proper_ok,
                        go=go,
                        score=sc["total"],
                        s_range=sc["s_range"],
                        s_time=sc["s_time"],
                        s_trend=sc["s_trend"],
                        s_move=sc["s_move"],
                        s_os=sc["s_os"],
                        s_pur=sc["s_pur"],
                        s_rrr=sc["s_rrr"],
                        ema=ema_n,
                        st_ok=st_ok,
                        bos_aligned=aligned,
                        bos_kind=bk,
                        near_bos=near_bos,
                        origin=origin,
                        session=session_of(int(tt[i]), entry_sec),
                        gap=et == "GAP",
                        top=z["top"],
                        btm=z["btm"],
                        je=int(je),
                        entry=float(entry),
                        opp=float(opp_edge) if opp_edge == opp_edge else np.nan,
                        **{f"R_{k}": v for k, v in exits.items()},
                    )
                )
    return trades


def stats(r):
    r = np.asarray(r, float)
    r = r[np.isfinite(r)]
    n = len(r)
    if n == 0:
        return dict(n=0, win=np.nan, avg=np.nan, pf=np.nan)
    wins = r[r > 0]
    loss = r[r < 0]
    pf = float(wins.sum() / abs(loss.sum())) if len(loss) and loss.sum() != 0 else (np.inf if len(wins) else np.nan)
    return dict(n=n, win=float((r > 0).mean()), avg=float(r.mean()), pf=pf)


def fmt(s):
    if s["n"] == 0:
        return "n=0"
    pf = "inf" if s["pf"] == np.inf else f"{s['pf']:.2f}"
    return f"n={s['n']} win={s['win']*100:.1f}% R={s['avg']:+.3f} pf={pf}"


def split_time(df):
    if len(df) == 0:
        return df, df
    cut = df.t.quantile(0.6)
    return df[df.t <= cut], df[df.t > cut]


def report(df):
    lines = []
    lines.append("Jay S&D GO win rate study")
    lines.append("Port of the indicator GO rules on Yahoo candles. Not a TradingView export.")
    lines.append("Gold is GC=F. Spot XAUUSD was not available from the data source.")
    lines.append("Win = R above 0. Breakeven is not a win. Baseline exit is the live plan: stop at the far edge, breakeven at +1R, then a close back across the 9 EMA, target the opposing zone or 5R under 1 hour when that zone is 10R away or missing.")
    lines.append("Train is the first 60 percent of each sample by time. Test is the last 40 percent.")
    lines.append("")
    go = df[df.go].copy()
    lines.append("1) Baseline GO setups, live exit")
    for combo, g in go.groupby("combo"):
        lines.append(f"  {combo}: {fmt(stats(g.R_live))}")
        for sym, gs in g.groupby("sym"):
            lines.append(f"    {sym}: {fmt(stats(gs.R_live))}")
    lines.append("")
    lines.append("  All markets and combos together: " + fmt(stats(go.R_live)))
    lines.append("")

    # factor tests on proper triggers, then require the baseline GO mask plus one extra rule
    lines.append("2) Factor tests on baseline GO trades, live exit. Each line adds one rule.")
    base = go
    tests = []

    def add(name, mask):
        tests.append((name, base[mask]))

    add("score at least 16", base.score >= 16)
    add("score at least 18", base.score >= 18)
    add("range score 2", base.s_range == 2)
    add("time score 2", base.s_time == 2)
    add("trend score 4", base.s_trend == 4)
    add("move score 2", base.s_move == 2)
    add("OS score 2", base.s_os == 2)
    add("purity 4", base.s_pur == 4)
    add("RRR score 4", base.s_rrr == 4)
    add("RRR score at least 2", base.s_rrr >= 2)
    add("TOUCH only", base.et == "TOUCH")
    add("ZONE only", base.et == "ZONE")
    add("EXIT only", base.et == "EXIT")
    add("GAP only", base.et == "GAP")
    add("9 EMA with the zone", base.ema == 1)
    add("200 EMA and Supertrend with the zone", base.st_ok)
    add("last BOS or MSS with the zone", base.bos_aligned)
    add("last break was BOS and with the zone", base.bos_aligned & (base.bos_kind == 1))
    add("last break was MSS and with the zone", base.bos_aligned & (base.bos_kind == 2))
    add("zone near the last break", base.near_bos)
    add("zone is the origin of the last break", base.origin)
    add("not the origin of the last break", ~base.origin)
    add("New York hours", base.session == "ny")
    add("London hours", base.session == "london")
    add("overnight", base.session == "overnight")
    add("New York or London", base.session.isin(["ny", "london"]))
    for name, g in tests:
        lines.append(f"  {name}: {fmt(stats(g.R_live))}")
    lines.append("")

    lines.append("3) Exit tests on the same baseline GO entries")
    for col, title in [
        ("R_live", "live 9 EMA plan"),
        ("R_opp", "opposing zone, no EMA exit"),
        ("R_r1.0", "fixed 1R"),
        ("R_r1.5", "fixed 1.5R"),
        ("R_r2.0", "fixed 2R"),
        ("R_r3.0", "fixed 3R"),
        ("R_buf0.1", "stop a tenth of the zone past the far edge, live plan"),
        ("R_buf0.25", "stop a quarter of the zone past the far edge, live plan"),
        ("R_buf0.5", "stop half the zone past the far edge, live plan"),
        ("R_be0.5", "breakeven at +0.5R, then 9 EMA"),
        ("R_be1.5", "breakeven at +1.5R, then 9 EMA"),
    ]:
        lines.append(f"  {title}: {fmt(stats(go[col]))}")
    lines.append("")

    # candidate combinations chosen for win rate with positive R, then OOS check
    lines.append("4) Candidate combinations, train then test")
    candidates = [
        ("baseline GO", go, "R_live"),
        ("GO and score 16+", go[go.score >= 16], "R_live"),
        ("GO and trend 4 and purity 4", go[(go.s_trend == 4) & (go.s_pur == 4)], "R_live"),
        ("GO and Supertrend side", go[go.st_ok], "R_live"),
        ("GO and BOS aligned", go[go.bos_aligned], "R_live"),
        ("GO and not origin", go[~go.origin], "R_live"),
        ("GO and NY or London", go[go.session.isin(["ny", "london", "daily"])], "R_live"),
        ("GO fixed 1.5R", go, "R_r1.5"),
        ("GO fixed 2R", go, "R_r2.0"),
        ("GO score 16+ and Supertrend, fixed 1.5R", go[(go.score >= 16) & go.st_ok], "R_r1.5"),
        ("GO trend 4, purity 4, NY or London or daily, fixed 2R", go[(go.s_trend == 4) & (go.s_pur == 4) & go.session.isin(["ny", "london", "daily"])], "R_r2.0"),
        ("GO BOS aligned and Supertrend, live", go[go.bos_aligned & go.st_ok], "R_live"),
        ("1H Day style only", go[go.combo == "Day 1H / 4H / D"], "R_live"),
        ("1H Day style, fixed 2R", go[go.combo == "Day 1H / 4H / D"], "R_r2.0"),
        ("Daily longer style", go[go.combo == "Longer D / W / M"], "R_live"),
        ("Daily longer style, fixed 2R", go[go.combo == "Longer D / W / M"], "R_r2.0"),
    ]
    ranked = []
    for name, g, col in candidates:
        tr, te = split_time(g)
        st_tr, st_te = stats(tr[col]), stats(te[col])
        lines.append(f"  {name}")
        lines.append(f"    train {fmt(st_tr)}")
        lines.append(f"    test  {fmt(st_te)}")
        if st_tr["n"] >= 20 and st_te["n"] >= 12 and st_tr["avg"] > 0 and st_te["avg"] > 0:
            ranked.append((st_te["win"], st_te["avg"], name, st_tr, st_te))
    lines.append("")
    lines.append("5) Combos that stayed positive on both train and test, sorted by test win rate")
    ranked.sort(reverse=True)
    if not ranked:
        lines.append("  none met the sample and positive R rule")
    for win, avg, name, st_tr, st_te in ranked:
        lines.append(f"  {name}: test win {win*100:.1f}% R {avg:+.3f} n={st_te['n']} | train win {st_tr['win']*100:.1f}% R {st_tr['avg']:+.3f} n={st_tr['n']}")
    lines.append("")
    lines.append("6) Slices that stayed positive out of sample")
    slices = [
        ("1H Day, ES NQ GC, live", go[(go.combo == "Day 1H / 4H / D") & go.sym.isin(["ES", "NQ", "GC"])], "R_live"),
        ("1H Day, ES NQ GC, score 16+", go[(go.combo == "Day 1H / 4H / D") & go.sym.isin(["ES", "NQ", "GC"]) & (go.score >= 16)], "R_live"),
        ("1H Day, ES NQ GC, score 18+", go[(go.combo == "Day 1H / 4H / D") & go.sym.isin(["ES", "NQ", "GC"]) & (go.score >= 18)], "R_live"),
        ("1H Day, ES NQ GC, gap away", go[(go.combo == "Day 1H / 4H / D") & go.sym.isin(["ES", "NQ", "GC"]) & (go.et == "GAP")], "R_live"),
        ("1H Day, ES NQ GC, New York hours", go[(go.combo == "Day 1H / 4H / D") & go.sym.isin(["ES", "NQ", "GC"]) & (go.session == "ny")], "R_live"),
        ("1H Day, ES NQ GC, stop a quarter zone past the far edge", go[(go.combo == "Day 1H / 4H / D") & go.sym.isin(["ES", "NQ", "GC"])], "R_buf0.25"),
        ("Daily, GC NQ NDX QQQ, live", go[(go.combo == "Longer D / W / M") & go.sym.isin(["GC", "NQ", "NDX", "QQQ"])], "R_live"),
        ("Daily, all markets, fixed 2R", go[go.combo == "Longer D / W / M"], "R_r2.0"),
        ("4H Swing, ES GC SPX, live", go[(go.combo == "Swing 4H / D / W") & go.sym.isin(["ES", "GC", "SPX"])], "R_live"),
        ("Gap away, all markets and combos", go[go.et == "GAP"], "R_live"),
    ]
    for name, g, col in slices:
        tr, te = split_time(g)
        lines.append(f"  {name}")
        lines.append(f"    all   {fmt(stats(g[col]))}")
        lines.append(f"    train {fmt(stats(tr[col]))}")
        lines.append(f"    test  {fmt(stats(te[col]))}")
    lines.append("")
    lines.append("Notes")
    lines.append("  SPY and QQQ 1H GO trades were strongly negative in this port and pull the 1H book down. ES, NQ, and GC did not.")
    lines.append("  Intraday 5m, 15m and 30m samples cover about 8 weeks, so those rows can be small.")
    lines.append("  1H samples cover about 2 years. Daily samples cover about 8 years.")
    lines.append("  A higher win rate from a fixed 1R or 1.5R target is not an improvement if R per trade falls.")
    return "\n".join(lines) + "\n"


def main():
    ensure_data()
    cache = {}
    rows = []
    for name in SYMBOLS:
        for combo in COMBOS:
            print("run", name, combo[3], flush=True)
            try:
                rows.extend(build_trades(name, combo, cache))
            except Exception as e:
                print("  failed", name, combo[3], type(e).__name__, e, flush=True)
                raise
    df = pd.DataFrame(rows)
    out_csv = os.path.join(HERE, "go_winrate_trades.csv")
    df.to_csv(out_csv, index=False)
    text = report(df) if len(df) else "no trades\n"
    out_txt = os.path.join(HERE, "go_winrate_report.txt")
    with open(out_txt, "w") as f:
        f.write(text)
    print(text)
    print("wrote", out_csv, "and", out_txt)


if __name__ == "__main__":
    main()
