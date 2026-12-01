# TrueChart

Paste a Solana coin address, get a one-word trust verdict in about 3 seconds: Risky, Thin, No flags, or Unverified. This repo is private. The job here is the frontend (`web/`).

## Run it with sample data (no keys needed)

```
TC_DEMO=1 python3 server/app.py 8799
```

Open http://127.0.0.1:8799/. Python 3 standard library only, nothing to install.

In demo mode the home page and trending page use a saved list, and coin pages work for any coin in that list. Two extra states are made up: `/coin/thin` and `/coin/unverified` (real coins with one number changed; the JSON says so in `sample_note`). Add `server/demo/<mint>.json` files to try other states. The pay page needs the real server and does not work in demo mode.

## Pages (`web/`)

| file | route |
|---|---|
| `check.html` | `/` and `/coin/<mint>`: paste box and result |
| `trending.html` | `/trending`: the list with a verdict per row |
| `how.html` | `/how` |
| `creators.html` | `/creators` |
| `pay.html` | `/pay` |
| `site.css`, `site.js` | shared styles, header and footer |

Plain HTML, CSS and JS, no build step. A change shows on reload. Check every change at 1440 and 390 wide, in light and dark.

## Rules the design has to keep

- **No flags is not safe.** "No flags" means none of the checks raised a flag. Never use the words safe, verified or trusted.
- **Say what could not be seen.** The "cannot see" box on a coin page is deliberate.
- **Risky and Thin are defined on the page** in one line each (see `trending.html`).
- **Facts carry their source**: chain reads versus market data. Do not blur them.
- One accent colour, two fonts, no looping animation, no filler stats.

## Leave alone

`core/` and `server/app.py` hold the verdict logic and the API. Please ask before changing them. The JSON the pages read is what `server/demo/*.json` shows.

Tests: `for t in tests/test_*.py; do python3 $t; done`
