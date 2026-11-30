# Halfway entries (Jay 2026-11-29): price leaves the entry zone, then often pulls back only part of the way and runs on
# without ever touching the zone. Is there something between the zone and price worth entering at?
# Zones from zone_struct.zones (the indicator's rules) on the lab exports (5m Scalping, 1h Day, 6 symbols).
# For every zone A whose move away reached at least 3R (R = A's entry to its stop) before price came back:
#   reach     did the pullback reach 50% of the move, did it reach A, or did price run on (new extreme) first
#   entries   A        limit at A's near edge (today's trade)
#             NEW      a fresh same side zone that formed inside the move (between A and the extreme), its own stop
#             HALF50   limit at 50% of the move (A's near edge to the extreme so far), stop a quarter of the move past it
#             HALF50W  the same limit, stop at A's stop (wide)
#             LTF      (1h only, the last 5 weeks where 5m data overlaps) a fresh 15m zone between A and price, own stop
#   each entry only while A is still untouched; on the entry candle only its close counts in our favour; exit: target the nearest fresh opposing zone (else 5R), breakeven at
#   +1R then out on a close back across the 9 EMA; stop and target in one candle = stop
# Usage: python lab_halfway_entry.py <lab/all dir>
import sys, os, numpy as np, pandas as pd
sys.argv += [""] if len(sys.argv) < 2 else []
D = sys.argv[1]
HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "zone_struct.py")).read()
g = {"np": np, "os": os}
exec("def zones" + src.split("\ndef zones")[1].split("\n    return out\n")[0] + "\n    return out\n", g)
zones = g["zones"]
SYMS = ["BTCUSD", "ETHUSD", "NQ", "US30", "USOIL", "NVDA"]

def load(sym, style):
    f = os.path.join(D, f"{sym}_{style}.csv")
    if not os.path.exists(f): return None
    df = pd.read_csv(f)[["t", "o", "h", "l", "c"]].dropna().reset_index(drop=True)
    if len(df) < 500: return None
    df["dt"] = pd.to_datetime(df.t, unit="s", utc=True); return df

def zlist(df):
    idx = {t: i for i, t in enumerate(df.dt)}
    out = []
    for z in zones(df):
        i = idx[z["imp"]]; out.append(dict(sup=z["sup"], top=z["top"], btm=z["btm"], i=i, t0=idx[z["t0"]]))
    return out

def life(z, h, l, c, n):
    # first touch index and break index (close through the far edge) after the move out
    tt = br = None
    for k in range(z["i"] + 1, n):
        if tt is None and ((h[k] >= z["btm"]) if z["sup"] else (l[k] <= z["top"])): tt = k
        if (c[k] > z["top"]) if z["sup"] else (c[k] < z["btm"]): br = k; break
    z["touch"] = tt; z["brk"] = br

def walk(o, h, l, c, e9, j, e, stop, tgt, d):
    risk = (e - stop) * d
    if risk <= 0: return None
    rt = (tgt - e) * d / risk; on = False; st = stop
    for i in range(j, len(c)):
        fav = ((h[i] - e) if d == 1 else (e - l[i])) / risk
        # the entry candle: its extreme may have come before the fill, so only its close counts in our favour
        if i == j: fav = (c[i] - e) * d / risk
        if (l[i] <= st) if d == 1 else (h[i] >= st): return (st - e) * d / risk
        if fav >= rt: return rt
        if on and ((c[i] < e9[i]) if d == 1 else (c[i] > e9[i])): return (c[i] - e) * d / risk
        if fav >= 1 and not on: on = True; st = e
    return None

def target(zs, k, e, d, risk):
    # nearest fresh opposing zone's near edge beyond the entry, at candle k
    best = None
    for z in zs:
        if z["sup"] == (d == 1) and z["i"] < k and (z["touch"] is None or z["touch"] >= k):
            p = z["btm"] if d == 1 else z["top"]
            if (p - e) * d > 0 and (best is None or (p - e) * d < (best - e) * d): best = p
    return best if best is not None else e + 5 * risk * d

def run(df, ltf=None):
    o, h, l, c = (df[k].values for k in "ohlc"); n = len(c)
    e9 = pd.Series(c).ewm(span=9, adjust=False).mean().values
    zs = zlist(df)
    for z in zs: life(z, h, l, c, n)
    if ltf is not None:
        for z in ltf: life(z, *ltf_hlc, len(ltf_hlc[2]))
    R = {k: [] for k in ("A", "NEW", "HALF50", "HALF50W", "LTF")}; reach = {"ran on": 0, "50% not A": 0, "A": 0, "under 50%": 0}
    for A in zs:
        d = -1 if A["sup"] else 1; hgt = A["top"] - A["btm"]
        near = A["btm"] if A["sup"] else A["top"]; stop = (A["top"] + 0.1 * hgt) if A["sup"] else (A["btm"] - 0.1 * hgt)
        risk = (near - stop) * d
        end = A["touch"] if A["touch"] is not None else (A["brk"] if A["brk"] is not None else n)
        end = min(end, A["i"] + 300, n)
        # the move away: the extreme so far, armed once it is 3R past the entry edge
        X = None; armed = None; half_k = None; half_px = None; maxpb = 0.0
        for k in range(A["i"] + 1, end):
            ext = h[k] if d == 1 else l[k]
            if X is None or (ext - X) * d > 0:
                X = ext
                continue
            if armed is None and (X - near) * d >= 3 * risk: armed = k
            if armed is not None:
                mid = near + 0.5 * (X - near)
                pb = ((X - l[k]) if d == 1 else (h[k] - X)) / max((X - near) * d, 1e-12)
                maxpb = max(maxpb, pb)
                if half_k is None and ((l[k] <= mid) if d == 1 else (h[k] >= mid)): half_k = k; half_px = mid; half_X = X
        if armed is None: continue
        touched = A["touch"] is not None and A["touch"] < A["i"] + 300
        if touched: reach["A"] += 1
        elif half_k is not None: reach["50% not A"] += 1
        elif maxpb > 0: reach["under 50%"] += 1
        else: reach["ran on"] += 1
        if touched:
            tg = target(zs, A["touch"], near, d, risk); r = walk(o, h, l, c, e9, A["touch"], near, stop, tg, d)
            if r is not None: R["A"].append(r)
        if half_k is not None:
            leg = (half_X - near) * d
            for key, st in (("HALF50", half_px - 0.25 * leg * d), ("HALF50W", stop)):
                rk = abs(half_px - st); tg = target(zs, half_k, half_px, d, rk)
                r = walk(o, h, l, c, e9, half_k, half_px, st, tg, d)
                if r is not None: R[key].append(r)
        # a fresh same side zone formed inside the move, touched before A
        for B in zs:
            if B is A or B["sup"] != A["sup"] or not (A["i"] < B["i"] < end) or B["touch"] is None or B["touch"] >= end: continue
            if not ((B["btm"] > A["top"]) if d == 1 else (B["top"] < A["btm"])): continue
            bh = B["top"] - B["btm"]; bn = B["btm"] if B["sup"] else B["top"]; bs = (B["top"] + 0.1 * bh) if B["sup"] else (B["btm"] - 0.1 * bh)
            tg = target(zs, B["touch"], bn, d, abs(bn - bs)); r = walk(o, h, l, c, e9, B["touch"], bn, bs, tg, d)
            if r is not None: R["NEW"].append(r)
            break
        # a fresh 15m zone between A and price, touched first, while A is untouched
        if ltf is not None:
            t_a = df.t.values[A["i"]]; t_end = df.t.values[end - 1]
            for B in ltf:
                tb = ltf_t[B["i"]]
                if B["sup"] != A["sup"] or not (t_a < tb < t_end) or B["touch"] is None: continue
                tt = ltf_t[B["touch"]]
                if tt >= t_end: continue
                if not ((B["btm"] > A["top"]) if d == 1 else (B["top"] < A["btm"])): continue
                bh = B["top"] - B["btm"]; bn = B["btm"] if B["sup"] else B["top"]; bs = (B["top"] + 0.1 * bh) if B["sup"] else (B["btm"] - 0.1 * bh)
                k = int(np.searchsorted(df.t.values, tt, side="right")) - 1
                if k <= A["i"]: continue
                # walk on the 1h candles from that hour (entry filled inside it)
                tg = target(zs, k, bn, d, abs(bn - bs)); r = walk(o, h, l, c, e9, k, bn, bs, tg, d)
                if r is not None: R["LTF"].append(r)
                break
    return R, reach

def agg15(df):
    g15 = df.set_index("dt").resample("15min").agg(dict(t="first", o="first", h="max", l="min", c="last")).dropna().reset_index()
    return g15

tot = {}
for style in ("Scalping", "Day"):
    allR = {k: [] for k in ("A", "NEW", "HALF50", "HALF50W", "LTF")}; allreach = {}
    for s in SYMS:
        df = load(s, style)
        if df is None: continue
        ltf = None
        if style == "Day":
            f5 = load(s, "Scalping")
            if f5 is not None:
                m = agg15(f5); ltf = zlist(m)
                globals()["ltf_hlc"] = (m.h.values, m.l.values, m.c.values); globals()["ltf_t"] = m.t.values
        R, reach = run(df, ltf)
        for k in allR: allR[k] += R[k]
        for k, v in reach.items(): allreach[k] = allreach.get(k, 0) + v
    tf = "5m" if style == "Scalping" else "1h"
    n = sum(allreach.values())
    print(f"\n=== {tf} charts ({n} zones whose move reached 3R) ===")
    print("after the move, the pullback:", ", ".join(f"{k} {v} ({v / n:.0%})" for k, v in allreach.items()))
    print(f"{'entry':9s} {'trades':>6s} {'win%':>5s} {'avg R':>6s} {'total R':>8s}")
    for k, v in allR.items():
        if not v: continue
        a = np.array(v); print(f"{k:9s} {len(a):6d} {np.mean(a > 0):5.0%} {a.mean():6.2f} {a.sum():8.1f}   median {np.median(a):5.2f}  without the top 1%: {np.sort(a)[:int(len(a) * .99)].mean():5.2f}")
