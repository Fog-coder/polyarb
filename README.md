# PolyArb

An intramarket arbitrage bot for [Polymarket](https://polymarket.com), written in Python.

PolyArb scans binary prediction markets for moments when buying both outcomes costs less than the $1.00 they are guaranteed to pay out together. When it finds one, it can alert you on Telegram, wait for your approval, and place both legs of the trade through Polymarket's order book. A FastAPI backend keeps state in SQLite and serves a small web dashboard.

It started as a personal project to learn how market microstructure, exchange APIs and trading automation fit together. It ships in **simulation mode by default**, so you can watch it work without risking funds.

> **Not financial advice.** This is an educational project. Read [Limitations and risks](#limitations-and-risks) before pointing it at a funded wallet.

---

## The idea in one example

Every binary Polymarket market has two tokens, YES and NO. When the market resolves, exactly one of them is worth $1.00 and the other is worth $0. So one YES plus one NO (a "bundle") always redeems for $1.00.

Normally the best asks on the two sides add up to slightly more than $1.00. Sometimes, for a few seconds, they don't:

| | Best ask |
|---|---|
| YES | $0.47 |
| NO | $0.50 |
| **Bundle cost** | **$0.97** |

Buying one of each costs $0.97 and is guaranteed to return $1.00 at resolution:

```
edge_gross = 1.00 - (ask_yes + ask_no)            = 0.030
edge_net   = edge_gross - fee_rate - slippage_buf  = 0.030 - 0.002 - 0.003 = 0.025
```

PolyArb only acts when both the gross and the net edge clear configurable thresholds, and when the order book has enough depth at those prices to fill the full trade size on both sides.

---

## Features

- **Market scanner.** Pulls active markets from the Gamma API, filters them by volume, end date and a blacklist, then fetches YES/NO order books from the CLOB in batches and evaluates every market concurrently.
- **Edge calculation net of costs.** Gross edge minus a fee rate and a slippage buffer, plus a depth check so a "profitable" price that only has $3 behind it is ignored.
- **Bundle execution.** Buys an equal number of YES and NO tokens so the position is fully hedged, using limit orders at the observed asks through [`py-clob-client`](https://github.com/Polymarket/py-clob-client).
- **Three operating modes.**
  - `monitor`: scan and log only.
  - `semi_auto`: send a Telegram alert with **Approve / Skip** buttons for each opportunity.
  - `auto`: execute automatically, but only while the bot is **armed**.
- **Risk controls.** Daily loss limit, maximum capital locked, maximum open orders and maximum trades per day. A circuit breaker disarms the bot as soon as one of them is hit.
- **Early exit.** A position monitor checks the best bids on open bundles. If selling both sides now beats the entry cost (after fees and slippage) by a set margin, it exits early and frees the capital instead of waiting for the market to resolve.
- **Telegram control panel.** Start/stop the scanner, arm/disarm execution, switch mode, cancel all orders and edit key settings from your phone. Only the configured admin chat ID is accepted.
- **Web dashboard and REST API.** A single-page HTML dashboard served by FastAPI shows status, opportunities, settings and logs.
- **Simulation mode.** Real market data, fake orders. Every trade is logged and tagged `[SIM]`, and no credentials are needed.

---

## Architecture

```mermaid
flowchart LR
    subgraph Polymarket
        GAMMA[Gamma API<br/>market list]
        CLOB[CLOB API<br/>order books and orders]
    end

    subgraph Bot["bot/"]
        SCH[APScheduler]
        SCAN[Scanner<br/>fetch, filter, edge, depth]
        RANK[Ranker]
        RISK[Risk manager<br/>circuit breaker]
        EXEC[Bundle executor]
        MON[Position monitor<br/>early exit]
    end

    subgraph Backend["backend/"]
        API[FastAPI]
        STATE[BotState]
        DB[(SQLite)]
    end

    TG[Telegram bot]
    UI[Web dashboard]

    SCH --> SCAN --> RANK --> RISK --> EXEC
    SCH --> MON
    GAMMA --> SCAN
    CLOB --> SCAN
    EXEC --> CLOB
    MON --> CLOB
    SCAN --> DB
    EXEC --> DB
    EXEC --> STATE
    RISK --> STATE
    API <--> DB
    API <--> STATE
    UI <--> API
    TG <--> STATE
    TG -->|Approve / Skip| EXEC
```

### Scan cycle

Every `SCAN_INTERVAL_SECONDS` the scheduler runs one cycle:

1. **Fetch** up to `MAX_MARKETS_PER_SCAN` active markets from the Gamma API and upsert them into the database.
2. **Filter** out closed, expired, low-volume and blacklisted markets.
3. **Read books.** Collect every YES/NO token ID and fetch all order books in batched requests.
4. **Evaluate** each market in parallel: best asks, gross and net edge, depth at the best price.
5. **Rank** surviving opportunities by net edge and store the top five.
6. **Act** according to the mode: log (`monitor`), ask on Telegram (`semi_auto`) or check the risk limits and execute (`auto` + armed).

A second job, the position monitor, runs at half the scan frequency and looks for early-exit opportunities on open positions.

### Execution

A bundle is two orders on two different order books, so it can never be truly atomic. The executor sizes both legs to the **same number of tokens** (that is what makes the payout a guaranteed $1.00 per pair), places them as limit orders at the observed asks, and tracks each leg through an explicit state machine:

```
detected → approved → leg1_placed → leg1_filled → leg2_placed → leg2_filled → bundle_complete
                           │                           │
                           └─ timeout → cancelled      └─ timeout / partial → partial_fill → alert_manual
```

If the first leg does not fill within `LEG1_TIMEOUT_SECONDS`, it is cancelled and nothing else happens. If the second leg fails or only partially fills, the position is flagged and you get a Telegram alert so you can decide whether to hedge or unwind by hand. Execution runs off the event loop, so a slow order never blocks the scanner, Telegram or the API.

---

## Tech stack

| Layer | Tools |
|---|---|
| Language | Python 3.11+ |
| Exchange | Polymarket Gamma API, CLOB API, `py-clob-client`, `web3` (Polygon) |
| Scheduling | APScheduler (`AsyncIOScheduler`) |
| HTTP | `httpx` (async) |
| API and persistence | FastAPI, Uvicorn, SQLAlchemy 2, SQLite, Pydantic Settings |
| Notifications and control | `python-telegram-bot` v21 |
| Frontend | Single HTML file, vanilla JS |
| Tests | `pytest`, `pytest-asyncio` |

---

## Getting started

### 1. Install

```bash
git clone https://github.com/Fog-coder/arb_bot.git
cd arb_bot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure

```bash
cp .env.example .env
mkdir -p db
```

For a first run you only need to keep `SIMULATION=true`. Polymarket credentials are not required in simulation mode, because market data comes from public endpoints.

To control the bot from Telegram, create a bot with [@BotFather](https://t.me/BotFather) and set:

```env
TELEGRAM_BOT_TOKEN=...
TELEGRAM_ADMIN_CHAT_ID=...   # your own chat ID; every other chat is rejected
```

### 3. Run

```bash
python run_all.py
```

This starts the FastAPI server on port 8000 and the Telegram bot in the same process. Then:

- open the dashboard at **http://localhost:8000/ui/polyarb-dashboard.html**,
- click **Start Scanner** (or send `/startbot` on Telegram),
- watch opportunities and logs come in.

The interactive API docs are at http://localhost:8000/docs.

### 4. Run the tests

```bash
pytest
```

---

## Going live (read this first)

Live trading needs a funded Polymarket account and L2 API credentials.

1. Put your wallet private key and proxy (funder) address in `.env`:
   ```env
   POLYMARKET_PRIVATE_KEY=...
   POLYMARKET_FUNDER_ADDRESS=...   # your Polymarket proxy wallet, shown in your profile settings
   POLYMARKET_SIGNATURE_TYPE=1
   ```
2. Derive the API key, secret and passphrase:
   ```bash
   python scripts/setup_auth.py
   ```
   and copy the printed values into `.env`.
3. Set `SIMULATION=false`, start with a **small** `TRADE_SIZE_USDC` and tight risk limits, and use `semi_auto` mode until you trust what you see.

Use a dedicated wallet that holds only what you are willing to lose. Never commit `.env`; it is already in `.gitignore`.

---

## Configuration

All settings live in `.env` (see [`.env.example`](.env.example)). The most important ones:

| Variable | Default | Meaning |
|---|---|---|
| `SIMULATION` | `true` | Use fake orders instead of real ones |
| `BOT_MODE` | `semi_auto` | `monitor`, `semi_auto` or `auto` |
| `MIN_EDGE_GROSS` | `0.025` | Minimum `1 - (ask_yes + ask_no)` |
| `MIN_EDGE_NET` | `0.020` | Minimum edge after fees and slippage buffer |
| `MIN_MARKET_VOLUME_USD` | `5000` | Skip thinner markets |
| `TRADE_SIZE_USDC` | `50` | Approximate USDC committed per bundle |
| `LEG1_TIMEOUT_SECONDS` | `3` | Cancel the first leg if it has not filled by then |
| `MAX_OPEN_ORDERS` | `3` | Risk limit |
| `MAX_CAPITAL_LOCKED_USDC` | `500` | Risk limit |
| `DAILY_LOSS_LIMIT_USDC` | `30` | Risk limit; the circuit breaker disarms the bot when it is hit |
| `MAX_TRADES_PER_DAY` | `20` | Risk limit |
| `SCAN_INTERVAL_SECONDS` | `5` | Time between scan cycles |
| `MAX_MARKETS_PER_SCAN` | `200` | Markets fetched per cycle |
| `EARLY_EXIT_ENABLED` | `true` | Turn the position monitor on or off |
| `MIN_EARLY_EXIT_PROFIT_PERCENT` | `0.020` | Net margin required to exit before resolution |

Scan interval, minimum net edge, markets per scan and trade size can also be changed at runtime from the Telegram settings menu; changes are written back to `.env`.

---

## Telegram commands

| Command | What it does |
|---|---|
| `/start` | Open the main menu with inline buttons |
| `/status` | Running state, armed state, mode, open orders, capital locked, daily PnL |
| `/startbot` / `/stopbot` | Start or stop the background scanner |
| `/arm` / `/disarm` | Allow or block order execution (scanning continues either way) |
| `/mode` | Switch between `monitor`, `semi_auto` and `auto` |
| `/cancelall` | Cancel every open order on the exchange |

In `semi_auto` mode each opportunity arrives as a message with **Approve** and **Skip** buttons.

---

## REST API

| Method | Path | Description |
|---|---|---|
| `GET` | `/health` | Liveness and database check |
| `GET` | `/status` | Current bot state |
| `GET` | `/opportunities` | Recent opportunities |
| `POST` | `/opportunities/{id}/approve` | Execute a detected opportunity |
| `GET` | `/orders` | Order history |
| `POST` | `/orders/cancel-all` | Cancel all open orders |
| `GET` | `/positions` | Open and closed positions |
| `GET` | `/logs` | Event log |
| `GET` | `/settings` | Current configuration |
| `POST` | `/bot/start`, `/bot/stop` | Start or stop the scanner |
| `POST` | `/bot/arm`, `/bot/disarm` | Allow or block execution |

The API has no authentication and allows all CORS origins. Run it on `localhost` or behind a private network; do not expose port 8000 to the internet.

---

## Project structure

```
arb_bot/
├── bot/
│   ├── scheduler.py            # scan cycle and position-monitor jobs
│   ├── scanner/                # Gamma market fetcher, CLOB order books, edge math, position monitor
│   ├── opportunity_engine/     # filters, ranking, blacklist
│   ├── execution_engine/       # order manager, bundle and exit executors, state machine, partial-fill guard
│   └── risk/                   # risk limits and circuit breaker
├── backend/
│   ├── main.py                 # FastAPI app, serves the dashboard under /ui
│   ├── api/                    # REST routes
│   ├── models/ schemas/ repositories/
│   └── core/                   # in-memory bot state, runtime settings
├── tg_bot/                     # Telegram bot, handlers, keyboards, admin check
├── frontend/                   # single-file HTML dashboard
├── scripts/                    # API credential setup, DB reset, Telegram test
├── tests/                      # pytest suite
├── docs/                       # design notes (in Italian)
└── run_all.py                  # starts API + Telegram bot
```

---

## Limitations and risks

Honest notes, because arbitrage bots are easy to oversell.

- **Opportunities are rare and short-lived.** Polymarket's books are watched by faster, better-capitalised bots. A 2–3% gap on a liquid market usually closes in well under a second. Polling every few seconds over HTTP will miss most of them; a competitive version would need WebSocket feeds and co-located infrastructure.
- **Legging risk.** The two legs are separate orders. If YES fills and NO does not, you hold an unhedged directional position. Timeouts, cancellation and manual alerts reduce this risk but cannot remove it.
- **Fees are a parameter, not a lookup.** The fee rate and slippage buffer are fixed values in the edge calculation. Polymarket's fee schedule varies by market and changes over time, so check the current fees before relying on the net edge.
- **Capital is locked until resolution** unless an early exit triggers, which can be months for long-dated markets.
- **Resolution risk.** Payout depends on Polymarket's resolution process. Disputed or ambiguous outcomes are out of the bot's control.
- **Multi-outcome markets** (negative-risk markets with more than two outcomes) are not handled; the scanner only looks at binary YES/NO pairs.
- **Single-user design.** One admin chat ID, one wallet, no API authentication, SQLite.
- **Regulatory restrictions.** Polymarket is not available in every country. Check that you are allowed to use it where you live.

## Roadmap

- WebSocket order-book streaming instead of polling
- Live fee lookup per market
- Support for negative-risk multi-outcome markets
- Backtesting on recorded order-book snapshots
- Docker image and a lightweight deployment for a Raspberry Pi

---

## Disclaimer

This software is provided for educational purposes only. It is not financial advice, and nothing here suggests it will make money. Trading on prediction markets involves real risk of loss. You are responsible for your own keys, funds and compliance with local law. Use it at your own risk.
