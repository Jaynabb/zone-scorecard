# Does a supply or demand zone sitting close to a Break of Structure (BOS) or Market Structure Shift (MSS)
# line trade better than a zone that does not? Jay: a zone would appear close to the break of structure lines.
# Zones: zone_struct.py on the candle files (same reader as the fixtures). First touch only: limit at the near
# edge, stop at the far edge, target the nearest opposing zone, or 2R when none is ahead. A candle that hits
# stop and target counts as the stop. BOS / MSS: swing length 7, confirmed after 7 candles, break on the close
# (Lenny_Kiruthu defaults). A zone is NEAR a break when the broken swing price sits inside the zone or within
# 1 typical body of it, and the break printed after the zone's move out and before the first touch.
# ORIGIN: a demand whose high is within 1 typical body of the swing low that launched a bullish break, or a
# supply whose low is within 1 typical body of the swing high that launched a bearish break.
# Result on public 5m (from 2026-11-02) and 1H (from 2026-06-30) candles, BTCUSD ETHUSD NQ USOIL US30, 19686 first
# touches: a break after the zone formed and before the touch, within 3 typical bodies, -0.25R (1039) against
# -0.02R (18647). Origin -0.39R (499). Any earlier break within 1 typical body -0.05R (15142) against 0.00R (4544).
# Not wired into the score or the GO rules.
# Usage: python lab_bos_proximity.py <dir with SYMBOL_5m_ohlc.csv and SYMBOL_1h_long.csv>
import sys, os, glob, numpy as np, pandas as pd
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import zone_struct as zs

D = sys.argv[1]
SWING = 7
NEAR = 1.0
MAXB = 200

def load(path):
    df = pd.read_csv(path)[["t", "o", "h", "l", "c"]].dropna().drop_duplicates("t").sort_values("t").reset_index(drop=True)
    df["dt"] = pd.to_datetime(df.t, unit="s", utc=True).dt.tz_convert("America/New_York")
    return df

def bos_events(df, swing=SWING, use_hl=False):
    h, l, c = df.h.values, df.l.values, df.c.values
    n = len(c)
    prev_h = prev_l = np.nan
    prev_h_i = prev_l_i = -1
    high_live = low_live = False
    last_break = 0
    out = []
    for i in range(n):
        if i >= 2 * swing:
            k = i - swing
            if h[k] == np.max(h[k - swing:i + 1]):
                prev_h = h[k]
                prev_h_i = k
                high_live = True
            if l[k] == np.min(l[k - swing:i + 1]):
                prev_l = l[k]
                prev_l_i = k
                low_live = True
        up = h[i] if use_hl else c[i]
        dn = l[i] if use_hl else c[i]
        if high_live and not np.isnan(prev_h) and up > prev_h:
            kind = "MSS" if last_break == -1 else "BOS"
            out.append(dict(i=i, px=prev_h, swing_i=prev_h_i, side=1, kind=kind, origin_px=prev_l, origin_i=prev_l_i))
            high_live = False
            last_break = 1
        if low_live and not np.isnan(prev_l) and dn < prev_l:
            kind = "MSS" if last_break == 1 else "BOS"
            out.append(dict(i=i, px=prev_l, swing_i=prev_l_i, side=-1, kind=kind, origin_px=prev_h, origin_i=prev_h_i))
            low_live = False
            last_break = -1
    return out

def dist_to_zone(px, top, btm):
    if btm <= px <= top:
        return 0.0
    return btm - px if px < btm else px - top

def first_touch(df, z):
    # first candle after the move out that trades back into the zone, after a candle closed back outside
    h, l, c = df.h.values, df.l.values, df.c.values
    i0 = int(df.index[df.dt == z["imp"]][0]) if (df.dt == z["imp"]).any() else None
    if i0 is None:
        hit = df.index[df.dt >= z["imp"]]
        if len(hit) == 0:
            return None
        i0 = int(hit[0])
    left = False
    for i in range(i0 + 1, len(c)):
        if z["sup"]:
            if c[i] < z["btm"]:
                left = True
            if left and h[i] >= z["btm"]:
                return i
            if c[i] >= z["top"]:
                return None
        else:
            if c[i] > z["top"]:
                left = True
            if left and l[i] <= z["top"]:
                return i
            if c[i] <= z["btm"]:
                return None
    return None

def walk(df, z, je):
    o, h, l, c = df.o.values, df.h.values, df.l.values, df.c.values
    d = -1 if z["sup"] else 1
    near = z["btm"] if z["sup"] else z["top"]
    far = z["top"] if z["sup"] else z["btm"]
    e = near if (o[je] - near) * d > 0 else o[je]
    risk = (e - far) * d
    if risk <= 0:
        return np.nan
    # opposing zone target filled by caller via z["tgt"]
    tgt = z.get("tgt", np.nan)
    if np.isnan(tgt) or (tgt - e) * d <= 0:
        tgt = e + d * 2 * risk
    end = min(je + MAXB, len(c))
    for i in range(je, end):
        if (l[i] <= far) if d == 1 else (h[i] >= far):
            return (far - e) * d / risk
        if (h[i] >= tgt) if d == 1 else (l[i] <= tgt):
            return (tgt - e) * d / risk
    return (c[end - 1] - e) * d / risk

def opposing_target(zones, z, price):
    best = np.nan
    for o in zones:
        if o["sup"] == z["sup"]:
            continue
        edge = o["top"] if z["sup"] else o["btm"]
        if z["sup"] and edge < price and (np.isnan(best) or edge > best):
            best = edge
        if (not z["sup"]) and edge > price and (np.isnan(best) or edge < best):
            best = edge
    return best

rows = []
files = []
for p in sorted(glob.glob(os.path.join(D, "*_1h_long.csv"))):
    files.append((os.path.basename(p).split("_")[0], "1h", p))
for p in sorted(glob.glob(os.path.join(D, "*_5m_ohlc.csv"))):
    files.append((os.path.basename(p).split("_")[0], "5m", p))

for sym, tf, path in files:
    df = load(path)
    if len(df) < 80:
        continue
    zones = zs.zones(df)
    ev = bos_events(df)
    body = np.abs(df.c.values - df.o.values)
    for z in zones:
        je = first_touch(df, z)
        if je is None or je < 30:
            continue
        yard = float(np.median(body[max(0, je - 20):je]))
        near_px = z["btm"] if z["sup"] else z["top"]
        z = dict(z)
        z["tgt"] = opposing_target(zones, z, near_px)
        R = walk(df, z, je)
        if np.isnan(R):
            continue
        imp_i = int(df.index[df.dt == z["imp"]][0]) if (df.dt == z["imp"]).any() else je
        near = origin = False
        kind = ""
        for e in ev:
            if e["i"] <= imp_i or e["i"] >= je:
                continue
            if dist_to_zone(e["px"], z["top"], z["btm"]) <= NEAR * yard:
                near = True
                kind = e["kind"]
            if not np.isnan(e["origin_px"]):
                if (not z["sup"]) and e["side"] == 1 and abs(z["top"] - e["origin_px"]) <= NEAR * yard:
                    origin = True
                if z["sup"] and e["side"] == -1 and abs(z["btm"] - e["origin_px"]) <= NEAR * yard:
                    origin = True
        rows.append(dict(sym=sym, tf=tf, R=R, near=near, origin=origin, tagged=near or origin, kind=kind, sup=z["sup"]))

df = pd.DataFrame(rows)
pd.set_option("display.width", 200)
print("trades", len(df))
if len(df) == 0:
    raise SystemExit(0)

def show(title, g):
    print("\n" + title)
    print(g.R.agg(["mean", "count"]).round(3).to_string())

print("\n1) Mean R per trade: zone near a BOS/MSS line vs not (n)")
print(df.groupby(["tf", "near"]).R.agg(["mean", "count"]).round(3).unstack())
print("\n2) Mean R: zone tagged near or origin vs neither")
print(df.groupby(["tf", "tagged"]).R.agg(["mean", "count"]).round(3).unstack())
print("\n3) By symbol and timeframe, tagged vs not")
print(df.groupby(["sym", "tf", "tagged"]).R.agg(["mean", "count"]).round(3).unstack())
print("\n4) Overall")
print(df.groupby("tagged").R.agg(["mean", "count"]).round(3))
print("near only", df.groupby("near").R.agg(["mean", "count"]).round(3).to_string())
print("origin only", df.groupby("origin").R.agg(["mean", "count"]).round(3).to_string())
# split half by row order within each file is not stored; use a simple even/odd index split as a stability check
df = df.reset_index(drop=True)
df["half"] = np.where(df.index < len(df) / 2, 1, 2)
print("\n5) Stability by first / second half of the trade list")
print(df.groupby(["half", "tagged"]).R.agg(["mean", "count"]).round(3).unstack())
