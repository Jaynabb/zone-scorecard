# Jay S&D: full indicator prompt

You are building (or working on) "Jay S&D", a TradingView Pine Script v6 overlay indicator for a supply and demand trader.
It finds supply and demand zones the way Jay draws them by hand, scores the nearest ones on a 20 point sheet, tells
Jay when a setup is a GO, manages the trade, and sends alerts to a scoring site. Follow every rule below exactly.
Plain English in all labels and tooltips. Never use em dashes anywhere.

indicator("Jay S&D", overlay=true, max_bars_back=500, max_boxes_count=500, max_labels_count=500, max_lines_count=500)

## 1. Timeframes (Trading Style)

Three timeframes per style: Low (entry zones, the targets), Mid (trend, scored), High (range and backing).
- Auto (default): the chart timeframe is Low. Mid / High step up: 1m 5m/15m, 3m 15m/1H, 5m 30m/1H, 15m 1H/4H,
  30m and 1H 4H/D, 2H to 4H D/W, D W/M, W M/3M.
- Presets: Scalping 5m/30m/1H, Scalping 5m/15m/1H, Day Trading 1H/4H/D, Swing 4H/D/W, Longer Swing D/W/M.
- Custom: three inputs, must go Low < Mid < High or runtime.error.
Higher timeframes use request.security; lower ones use request.security_lower_tf (cut to a few bars when not needed
so alerts do not run out of memory). Names print as DAILY, WEEKLY, MONTHLY, 4H, 15M; backing tags as +W, +M, +4H.

## 2. What a zone is (read only from how candles sit relative to each other, no preset sizes)

Leg in, base, leg out. The zone never holds the leg in or the leg out; only the base candles set its edges.
- Move out: a candle closes beyond the body of the candle before it, and beyond the base's bodies.
- Base: walking back from the move out, a candle is base while its range and the next candle's overlap by at least half.
  Max 10 base candles.
- Move in: the walk stops at a travelling candle (body 45%+ of its range and over 1.5x the base's median body). The candle
  right before the move out is also the move if it travels that way and closes past the rest of the base, unless the move
  out candle is over twice its size.
- Turn: the base starts at the candle with the most extreme body (lowest for demand, highest for supply), or an earlier
  one holding the extreme wick.
- The first base candle must not itself break out in the move out's direction (then it is part of the move).
- Pause: the base must hold a candle whose body is under half its range. A V turn of only full size candles is no zone.
- Sideways base: if price steps away and comes back to the extreme before the impulse, all of it is base.
- Edges, wick to body. Demand: lowest base wick to top of the highest base body. Supply: highest base wick to bottom of the
  lowest base body. On bases of 2+ candles a spike wick (over 3x the others' reach past the bodies and longer than its own
  body) is left out. Supply only: a one candle doji whose far wick is shorter than its body runs from the long wick to
  the body's far side. Demand dojis are always plain wick to body.
- Zero height base: fallback width of 1 typical body.
- Typical body = median body of the last 20 candles of that timeframe. Every size rule is a multiple of it.
- Departure: default 0, the zone is drawn the moment its move out candle closes, on every timeframe, so its first retest
  is on the chart. (Optional input: require price to leave by 1.5 typical bodies within 8 candles, 20 under 1 hour.)
- A base that keeps building from the same first candle replaces its shorter version.
- Zones as early as possible: Standby box at base close, zone at move out close.

## 3. Zone life

- Break: a candle of the zone's own timeframe closes through the far (wick) edge. Wicks through do not break it. A lower
  timeframe close does not break a higher timeframe zone.
- Retest: price comes back into the zone after a candle closed back outside. Consecutive candles inside are one visit.
- Late confirmed zones replay the bars since the impulse so retests are counted.
- Higher timeframe zones are judged once per finished candle of their timeframe.
- Newest base wins on the entry timeframe: when price returns to an older zone and bases again, the new base is the target
  and the older (origin) zone stays drawn dashed while it holds, shown twice as far from price as other old zones.
- A base whose candles and body side sit inside an older higher timeframe zone after that zone's impulse is a retest
  reaction, drawn faint, never a target. A base whose body is outside with only a wick reaching in is a new zone.
- An untested zone blocks a new same side base inside it (continuation); a retested one does not.
- Oppositional structure (OS): until the first retest, any close through an opposing zone of the same timeframe that
  already existed left of the base sets the flag.
- One And Done under 1 hour: zones under 1H are tradable once. Exception: if the first touch ran +1R before its stop, the
  second touch is a touch entry too.
- A zone touched twice or more is removed from the chart, unless touched exactly twice and it overlaps (any overlap) a same
  side zone of another shown timeframe touched two times or fewer. Touched three times or more never shows.
- Memory: up to 20 unbroken zones per timeframe and side; when full, forget the one farthest from price.
- Higher timeframe turn with an impulse but no clean base: drill down one timeframe and use the base inside the turn
  window at the turn's extreme (pending turns expire after 12 candles). An unclear base is refined in place.

## 4. Drawing

- Colors: Low supply #FF6B6B / demand #69DB7C (fill 78% transparent), Mid #E03131 / #089981 (70%), High #8B0000 / #004D40
  (60%). Widths 30 / 60 / 90 bars back from the last candle, or anchored to the base candle when that input is on.
- Show the nearest 3 per side per timeframe in full (supply above price, demand below). The rest that price has not closed
  through are dashed outlines (green demand, red supply), only within 10 typical bodies of their own timeframe, only for
  the chart timeframe and the one above.
- Targets: the closest supply above and closest demand below on the entry timeframe get a white outline, fill 40%
  transparent, and a label in the empty margin right of the last candle, wrapped at 90 characters, e.g.
  "DAILY DEMAND 84.11 - 86.30 TARGET +W" plus base count, retests with deepest retest share, OS, SCORE line, HOW line,
  TRADE line, and the GO / WAIT state. GO label color #2ECC71.
- Auto style: only the chart timeframe's zones by default. Higher TF Zones toggle draws Mid / High zones where they formed
  (base candle to first retest), one per side (the nearest; of those overlapping it, the biggest), with a margin tag naming
  timeframe and range. A zone overlapping a target gets its tag on its own box corner instead. Extend toggle runs them to
  the margin. A lower slot box covering the same level hides the higher copy; the label shows it as backing.
- Standby box: gray (solid dark gray border, fill 65% transparent) over base or doji candles just closed at the live edge.
  It grows while the base builds. While the next candle trades past the base bodies it turns green FORMING DEMAND or red
  FORMING SUPPLY, live; on that candle's close the real zone is drawn. Chart timeframe only, not scored.
- Gap away: the impulse body opens past the zone's near edge. Orange dotted box in the gap and an orange tag on the trade box.
- Minor zones (off by default): dotted wick zones at sharp swing turns with no full zone (push of 3 typical bodies).
  Never targets.
- Quick toggles first in settings: Dashed Zones, Higher TF Zones, Extend Higher TF Zones, Standby Box.
- Less is more: new visuals default off.

## 5. Trend (zig zag, 3 segment rule on closes)

Swings: a high is the highest of 10 candles to its left, confirmed after 2 closes. Alternating high, low, high.
- A close below the last swing low starts a downtrend; the swing high before the break is the control point; each later
  lower high becomes the control point; a close above it ends the downtrend and starts an uptrend. Mirror for up.
- Consolidation: trend not ended but failed to make a new extreme. Scored like no trend.
- Readout box top right, tiny text, one fact per line: High (context), Mid (scored, lookahead on so it matches the Mid
  chart), an Auto in-between row (1m 3M, 3m 5M, 5m 15M, 15m 30M, 30m 1H, 1H 2H, 2H 4H, 4H 12H, D 3D, W 2W), Low.
- Trend change lines: a line plus price scale tag at every price that changes the trend of each style timeframe
  (green UP, red DOWN). Lines on the same price share a label ("1H UP / 30M UP 61509").

## 6. High timeframe fib range

From the last High timeframe swing high and swing low, zone to zone: 100% at the bottom edge of the supply nearest the
swing high, 0% at the top edge of the demand nearest the swing low (High TF zone, else Mid, else the bare swing price).
If a newer zone of the same timeframe formed inside the range, that end moves to it (the one nearest price wins). Lines at
0, 25, 75, 100. Every zone of any timeframe reaching from the 100% up (or the 0% down) a quarter of the range is always
drawn to the margin and tagged.

## 7. Score (20 points, valid at 14+, at 16+ when Low is under 1 hour)

- Range (2): demand in the bottom 25% = 2, below 75% = 1; supply in the top 25% = 2, above 25% = 1.
- Time (2): base candles 1 to 3 = 2, 4 to 6 = 1, more = 0.
- Trend (4): Mid trend with the zone = 4 (2 if price must close through the control point to reach it), consolidation or
  range = 2, against = 0. A Low vs Mid split is noted on the label, not scored.
- Strength, move (2): price left the zone by 2x its height or more.
- Strength, OS (2): the move out broke opposing structure.
- Purity (4): fresh = 4, retouched once under 50% deep = 2, otherwise 0 (counting the visits before the one traded).
- RRR (4): entry at near edge, stop at far edge, target the opposite target zone. 5R+ = 4, 3R+ = 2.

## 8. Entries (TradePhantoms types)

- 1 TOUCH: purity 4, first retrace of a fresh zone, limit at the near edge. GO on Mid trend with the zone plus EMA signal
  with it, not on the score. Only on the first candle of the visit (a second candle is late).
  Counter trend touch under 1 hour: allowed with the EMA signal with the zone, score at least the valid score minus 4,
  and the entry edge within 1 band of session VWAP (hlc3, 1 and 2 SD; CFDs borrow the future's volume) or past VWAP on
  the trade's side. Hold for the target zone.
- 2 ZONE: purity 2 and with trend. Enter after a zone timeframe candle closes inside. Needs the score.
- 3 EXIT: purity 0, or counter trend at purity 2. Enter on the close back out. Needs the score.
- Gap away: entry live for the first two candles after the zone is confirmed.
- Labels say GO, or WAIT FOR RETEST / WAIT FOR A CLOSE INSIDE / WAIT FOR EMA / NO (one and done, late).
- A trend change level within 1R of the entry (2R under 1 hour) is flagged: those trades were about breakeven.

## 9. EMAs and trade management

- Three EMAs of the chart timeframe (inputs default 9/9/9, white). Signal on the Low timeframe, closed candles only.
  Flip rule default: full candle (wicks included) beyond the fast EMA. The signal stands until the opposite prints.
  EMA agreement gates a GO only when Low is under 1 hour.
- 9 EMA exit: entry at the near edge, stop at the far edge. At +1R stop to breakeven; then exit on the first Low
  timeframe candle that closes back across the fast EMA. On the entry candle only its close counts. BE and EXIT markers.
- Under 1 hour, when the opposing zone is 10R+ away or missing, take profit at 5R.
- Super Secret 200 EMA copy: 200 EMA green above / red below, Supertrend (10, 3), Buy / Sell labels on a close cross on
  the same side of the Supertrend.
- Daily highs and lows: today's (dashed, live) and the previous day's high (green) and low (red) across the chart, dated;
  dotted and marked "taken" once traded past.

## 10. Alerts

- On every bar close, alert() with JSON of both target zones and every score (an empty list when none) for the Zone
  Scorecard webhook (zone-scorecard.vercel.app). One alert per symbol: "Any alert() function call, Once per bar close".
- alertcondition "Price near a target zone" when price has covered 80% of the distance between the two targets.

## 11. Break of structure and market structure shift (optional, off by default)

Up to three timeframes, each with its own swing length (default 7). A swing high is the highest high of that many
candles on each side, confirmed only after those right-side candles have closed. A bullish break is a closed candle
past the last swing high; a bearish break is a closed candle past the last swing low. Close is the default; a
High and Low switch uses the wick instead. The first break, and any later break the same way as the last one, is a
BOS. A break the other way is an MSS. Lines run from the swing to the break candle, with a BOS or MSS label.
Optional HH, HL, LH and LL labels. Higher timeframes are read only after their candle closes.

These lines are the break itself. They do not replace the Trend Change Lines, which stay the live control point of
the scored 3 segment trend (swing length 10, confirmation 2, closes only). Oppositional structure stays a zone rule:
the move out closed through an opposing zone of the same timeframe. It is not a BOS or MSS.

Tag Zones Near A Break (off by default) writes a BREAK note on a zone when a BOS or MSS price sits inside it or
within 1 typical body, or when the zone is the origin the break left from. The note does not change the 20 point
score or the GO rules. lab_bos_proximity.py on public 5m and 1H candles, first touch, stop at the far edge:
zones with a break after they formed and before the first touch, within 3 typical bodies, made -0.25R (1039 trades)
against -0.02R for the rest. Origin zones made -0.39R (499). Any earlier break within 1 typical body made -0.05R
against 0.00R. Proximity is a chart note only until a test on the indicator's own GO trades says otherwise.

## 12. Optional GO and trade management (all default off)

Three switches sit last in the settings so saved charts keep their input ids. All three default off, so the old GO rule,
the stop at the far edge, and the alert JSON stay as they were until Jay turns a switch on.

- New York Session Only For GO: on an intraday chart, a setup is a GO only from 09:30 to 16:00 New York time. Otherwise
  the label says WAIT FOR NEW YORK SESSION. Daily and higher charts ignore the switch. go_side_depth_study.py, 1H GO
  with at least 2R room and the 9 EMA exit: New York hours test +0.460R over 181, train +0.174R over 272.
- Stop Buffer Past Far Edge: the stop moves past the far edge by Stop Buffer times the zone height, default 0.25.
  Risk to reward, the +1R price, and the trade line use that wider stop. Same study: train +0.313R over 573, test
  +0.343R over 382.
- Take Half Off At +1R: at +1R the chart marks HALF, half the position is treated as closed, and the runner stop moves
  to breakeven. The runner still uses the existing target and the 9 EMA exit. Same study: win rate about 48%, train
  +0.006R over 637, test +0.058R over 424.

## 13. Working rules

- Every zone rule change goes into ZONE_RULES.md first, is checked against zone_fixtures.csv with zone_struct.py (all
  must pass), then goes into jay_sd.pine with a version number in the commit.
- Every filter or entry rule is backed by a backtest in tradingview/*.py, its R per trade written in the code comment.
- New inputs are added last so existing chart settings keep their ids.
- Nothing repaints: higher timeframes read closed candles; signals are judged on closed candles.
