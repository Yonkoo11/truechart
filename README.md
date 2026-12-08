<div align="center">

# TrueChart

[![tests](https://github.com/Yonkoo11/truechart/actions/workflows/tests.yml/badge.svg)](https://github.com/Yonkoo11/truechart/actions/workflows/tests.yml)
![second source](https://img.shields.io/badge/CoinGecko_pool_vs_DexScreener-27_of_28_within_2x-3fb950)
![rug study](https://img.shields.io/badge/rug_study-1559_outcomes-121212)
[![live](https://img.shields.io/badge/live-truechartdex.com-3fb950)](https://truechartdex.com)

</div>

Paste a Solana coin address and get one word, Risky, Thin or Clear, with the reason. Live at https://truechartdex.com.

The word comes from what the chain and the pool show right now: who can still mint or freeze, how concentrated the holders are, whether the top holders were funded by one wallet, how much SOL is really in the pool, and what a small buy would do to the price. Market data (price, volume, chart) sits around it, so the page works as a coin page and not only as a checker.

"Clear" means none of the checks raised a flag. It does not mean safe. The page lists what it could not see.

## How the verdict is made

| Word | When |
|---|---|
| Risky | mint or freeze authority still set, a token-program extension that lets someone move, block or tax tokens, top 10 holders over half the supply, volume far above liquidity, or top holders funded by one wallet |
| Thin | under 1 SOL in the pool, under 100 holders, or a real 0.5 SOL buy quote moves the price 25% or more |
| Clear | none of the above |
| Unverified | no flag in authorities or funders, but pool depth and volume could not be read; also every NEAR coin that has no flag (pool depth and creator history are not read there) |

The rules are in `core/verdict.py` and the checks in `core/trust.py`. Chain reads go through Helius, market data through Solana Tracker, buy depth through Jupiter's public quote API. CoinGecko is a second source shown beside our own numbers and is never an input to the verdict.

## What is new since 1 Dec 2026

TrueChart existed before the Long Tail hackathon: the verdict, the chain checks, the paste box and the trending list. This repository is a squashed copy, so its history does not show that. Added from 1 Dec:

- **CoinGecko as a second source** (`core/coingecko.py`). Each coin page shows CoinGecko's pool size, 24h volume, holder count, authorities, honeypot flag and 24h holder history, and says whether the authorities and holder count agree with our reads. The page carries the "Data by CoinGecko API" credit.
- **Price chart** (1m to 4h candles) on every Solana coin page, a **New pools** page with a verdict on each new pool, and a **Watchlist** kept in the browser only.
- **Buy-depth check.** Coins whose pool type we cannot decode used to fall back to the vendor's liquidity figure, so a coin with an empty pool could read Clear. A Jupiter quote for a 0.5 SOL buy now flags those as Thin, and the coin page shows the live price impact.
- **Launch hardening**: one vendor call per cold coin however many people ask, per-visitor limits, a health check.
- **Measurements** of our own claims, rerunnable from `scripts/` (next section).

## Verify it yourself

Python 3.12 or newer, standard library only.

```
python3 -m unittest discover -s tests
```

Last run: `Ran 92 tests ... OK`.

Run the site on saved sample data, no keys needed:

```
TC_DEMO=1 python3 server/app.py 8799
```

Open http://127.0.0.1:8799/. Live checks need `HELIUS_API_KEY` and `SOLANATRACKER_API_KEY`, and `COINGECKO_API_KEY` for the second source (see `.env.example`).

The rug study, from the shipped database, no network:

```
python3 scripts/rug_report.py
```

```
n=1559 rug=1417 base 90.9% (95% 89.4%-92.2%); R1 1243, R2 1005
verdict Risky            409     89.2%     85.9%-91.9%   25.8%
verdict Thin             144     96.5%     92.1%-98.5%   9.8%
verdict Clear           1005     90.7%     88.8%-92.4%   64.4%
S_cluster                322     99.4%     97.8%-99.8%   22.6%
```

## What's real, and what we deliberately did not claim

| Capability | Status | Evidence |
|---|---|---|
| Verdict from chain reads and the pool | Built and live. 92 tests pass, none need the network. | `tests/`, CI badge above |
| CoinGecko pool figure matches DexScreener | Yes per pool: within 2x on 27 of 28 coins, median ratio 1.00. Its token-level total reads 0.51x (13 coins), so the page uses the per-pool figure. | `scripts/pools_study.py`, `research/pools.json` |
| Our vendor, CoinGecko and DexScreener agree on price and volume | Mostly. 50 coins read together. Vendor vs DexScreener price within 10% on 40 of 46, volume on 47 of 50. CoinGecko vs DexScreener price within 10% on 43 of 50, volume on 34 of 50. The CoinGecko liquidity column in this file is the token-level total, so it reads about half. | `scripts/matrix.py`, `research/matrix.json` |
| One pool understates a coin's depth | No. Total liquidity across all pools is within 1.5x of the top pool on 27 of 28 coins. | `scripts/pools_study.py` |
| CoinGecko holder counts match ours | Same-time reads only: within 2x on 15 of 17 coins read within an hour of each other, but on 30 of 51 across a 6-hour gap. Holder counts move fast. | `scripts/cg_holders_study.py`, `research/cg_holders.json` |
| A holder collapse predicts a drained pool | Not claimed. Coins whose holders later halved had a drained pool on 20 of 26, the others on 1 of 7, but that is after the fact. The page shows the drop and does not score it. | same |
| A Jupiter quote catches empty pools | Yes on the sample. On the first 20 trending rows tested, 12 turned Thin, and 10 of 10 coins checked by hand agreed with DexScreener (flagged coins had $0 liquidity there, unflagged ones real liquidity). A later set had 1 of 20. | `tests/test_depth.py` |
| The verdict predicts rugs | No. 90.9% of new coins in the study lost most of their pool or the top holders' stake, and Clear coins did the same (90.7%). Only the same-funder rule (S_cluster) and tiny pools (S_thin) beat the base rate. The label is loose (top 10 holders selling half within 24 hours counts), so we quote no rug rate for new coins. | `scripts/rug_report.py`, `docs/rug-study-prereg.md` |
| Check speed | 4 to 8 seconds for a coin nobody has checked yet, not 3. | measured on the live site |
| Load | Free host. One machine, 50 at a time, 500 requests per page: median 3.6 to 5.5 seconds, slowest 5% between 14 and 30 seconds, 3 to 7% of requests timing out or reset. Fine for one visitor, not for a crowd. | `scripts/loadtest.py` |
| Pools of a type we cannot decode | Buy-quote check only, no chain read of the reserves. | `core/trust.py` |
| NEAR | Risky or Unverified only. | `core/near_trust.py` |
| Paid creator profiles | Off on the live site until a hosted database is set. A stranger's paid update can no longer replace the creator wallet's (tested); the order scan reads the newest 500 transfers to the order's reference key, so more than 500 junk transfers inside one order's lifetime could still hide a real payment. Not run against real USDC yet. | `core/orders.py` |
| Client address behind a proxy | `TC_TRUST_PROXY=1` reads the last `X-Forwarded-For` entry, which is right only when the proxy appends the real address. Left off by default. | `server/app.py` |
| Tested with real traders | Not done. | none |

## Project layout

```
core/       verdict rules, chain checks, market data, CoinGecko reader, list refresh, paid profiles
server/     the web server (standard library) and sample data for demo mode
web/        plain HTML, CSS and JS pages, no build step
tests/      92 tests, no network
scripts/    measurements: matrix, pools, holder history, rug study, load test
research/   data the measurements read and wrote
docs/       the written-down rules of the rug study and of the first back-test
```

## License

MIT, see `LICENSE`. `web/qrcode.js` keeps its own license in `web/qrcode.LICENSE`.
