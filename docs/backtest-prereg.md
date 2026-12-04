Note: the scripts and database of this first back-test are not in the repository; the later rug study (`rug-study-prereg.md`) replaced it.

# Forecast back-test, pre-registered 2026-11-27 (written before any outcome exists)
Question: does any signal visible at 1h after launch predict a bad outcome at +24h better than the base rate, and better than Jupiter's own organicScore?
Sample: Solana tokens first seen in Jupiter /tokens/v2/recent; T0 snapshot at age >= 60 min; outcome snapshot >= 24h after T0. Eval set = T0 liquidity >= $1,000. Target N >= 300.
Bad outcome (fixed now): token absent from Jupiter at T24, OR liquidity null/0, OR liquidity <= 10% of T0, OR price <= 20% of T0.
Signals (fixed now, evaluated at T0):
- S_org: organicScoreLabel == "low"  (Jupiter's own; the bar to beat)
- S_hollow: liquidity < 50000 and stats24h volume (buy+sell) > 50 x liquidity
- S_conc: audit.topHoldersPercentage > 50
- S_auth: mint or freeze authority not disabled
- S_few: holderCount < 100
Report per signal: flagged n, precision (bad | flagged), recall, base rate, Wilson 95% interval. A signal ships only if its lower bound beats the base rate; it counts as our edge only if it adds precision over S_org.
Known bias: sample is whatever the recent feed shows when polled; survivors only appear if Jupiter indexes them.

## Amendment 2026-11-29 (made after seeing signal results on the invalid label, before seeing any result on the new label)
- Found: Jupiter T24 records are frozen for dead tokens (688 of 1,072 eval records last updated >6h before the read; median liquidity ratio exactly 1.00; "absent at T24" = 0). The label as written cannot detect a crash, so its 1.7% base rate is an artifact. Results on that label are discarded.
- Change: the outcome is read live from Solana Tracker (best pool liquidity and price now, `scripts/backtest_outcome.py`, stored as snapshot kind OUT). Pools missing or liquidity 0 counts as bad. The outcome time is the read time, always >= 24h after T0 (a later, longer horizon than prereg; stated).
- Unchanged: eval set, signals, bad-outcome thresholds, Wilson intervals, ship rule.

## Result 2026-11-29 (live-outcome label; n=1,072 eval tokens, 41 bad, base rate 3.8%, 95% 2.8-5.1%)
| signal | flagged | precision (95%) | verdict by the ship rule |
|---|---|---|---|
| S_org (Jupiter low) | 1,059 | 3.8% (2.8-5.1) | flags everything; no information |
| S_hollow | 4 | 75% (30-95) | lower bound beats base rate, but n=4; not enough to rely on |
| S_conc | 381 | 0.8% (0.3-2.3) | below base rate: fails |
| S_auth | 0 | n/a | never fires (pump.fun revokes authorities); untestable here |
| S_few | 1,053 | 2.7% (1.8-3.8) | below base rate: fails |
| our "Clear" (none of the four) | 16 | 69% (44-86) | worse than base rate; n=16 |
- Exploratory, not pre-registered (AUC of T0 features vs bad): holders 0.69, liquidity 0.67, mcap/liq 0.62, volume/liq 0.62, top-holder % 0.45, dev mints 0.45. Hot, liquid, widely held tokens fall furthest; concentration does not predict falling.
- Reading: the label (liquidity -90% or price -80% inside a day) measures hype retrace, not rugs. These signals are rug and concentration flags, so this test cannot confirm them, and it also gives them no support. S_cluster is not in the data at all.
- Not run: a rug-specific label (top holders or creator sold, pool drained by the creator), and S_cluster. Needs on-chain reads per token at T0 and later, about 10s each.
