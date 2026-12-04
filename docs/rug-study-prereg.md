# Rug back-test, pre-registered 2026-11-29 (written before any outcome exists)
Question: do our flags (S_conc, S_few, S_cluster, S_hollow, S_thin, S_auth) and our verdict words predict a rug, better than the base rate?
Why this replaces the price-collapse label: on the first back-test (docs/backtest-prereg.md result) popular tokens fell furthest, so that label measures hype retrace, not rugs.
Sample (amended 2026-11-29 before any outcome: the Jupiter new-token feed gave about 21 tokens a day with 30+ holders, and most tokens had no buyers, so there was nothing to rug): tokens appearing in Solana Tracker trending (1h, 6h and 24h lists, the same source as the home page) with liquidity >= $1,000 and 30+ holders, not already recorded. Population = coins a screener user is shown, not all launches. At collection (T0) we store the full `trust.check` result and the top-10 non-pool holder wallets with balances. Target N >= 300 with an outcome.
Outcome, read >= 24h after T0 (`scripts/rug_collect.py out`):
- R1 top holders exited: summed balance of the T0 top-10 wallets (read per wallet, getTokenAccountsByOwner) is <= 50% of its T0 value.
- R2 pool drained: best-pool liquidity (Solana Tracker) <= 10% of T0, or no pool.
- Rug = R1 or R2. Report R1 and R2 separately as well.
Tokens whose holder list was truncated at T0 (more than 3,000 holder accounts) are excluded from R1.
Predictors (fixed now): each flag code in the T0 check; the verdict word from core/verdict.py (Risky / Thin / Clear).
Report (`scripts/rug_report.py`): per predictor flagged n, rug precision, recall, base rate, Wilson 95% interval. A predictor is supported only if its lower bound beats the base rate; Clear is supported only if its rug rate's upper bound is below the base rate.
Known limits: the S_conc/S_cluster/S_few thresholds were set before seeing data but S_cluster was tuned on 40 launches (LINEAGTAVI is a known positive and is in sample if it recurs); pool-vault wallets other than poolId/curve are not excluded from holders (unverified); a creator who sells slowly over days is missed by a 24h window.

## Amendment 2026-11-29 (before any outcome was read)
Top-holder lists now exclude only wallets on a short list of known pool-program authorities (Meteora DAMM v2, Raydium v4 and CPMM). A first draft excluded every off-curve wallet; reversed after a security review, because a rugger can park supply in a PDA of their own program and hide it. Other off-curve holders stay counted and are reported as unknown_program_pct. Trigger: HLnpSz9h (a DAMM v2 pool authority) held 88% of one coin; FhVo3mqL (unidentified) held 80-90% of another. Coins recorded before this change whose top 10 contain a known authority are dropped from the report.

## Amendment 2026-12-01 (interim read of 104 outcomes seen: base rate 79.8%; S_cluster 23/23; Clear 79.4%; this amendment adds a predictor, changes no existing rule)
- New predictor, creator history, from the vendor's own deployer endpoint (no third-party lookup): at T0 `chk.creator = {total, graduated}` for the pool deployer (total includes the coin itself). Collected for tokens recorded from this amendment on; earlier tokens have no value and are left out of this predictor.
- C1 = creator total >= 10 and graduated = 0 (a serial launcher whose coins never graduated). C2 = creator total >= 10. Fixed now, before any outcome exists for tokens that carry the field.
- Same rug label (R1 or R2), same ship rule: supported only if the Wilson lower bound beats the base rate; and for the page to show it, it must add precision over S_cluster alone.
- Why the interim read matters: the base rate is about 80% on trending coins (vendor `risk.rugged` agreed on 8 of 8 spot checks of "drained" pools), so a flag only counts if it beats 80%. Final numbers wait for 300 outcomes as written.
