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

Buying one of each costs $0.97 and is guaranteed to return $1.00 at resolution. Before calling that a profit, PolyArb subtracts the costs of actually taking those asks:

```
edge_gross = 1.00 - (ask_yes + ask_no)                     = 0.030
taker_fee  = rate * (p * (1 - p)) ** exponent   per share, per leg (from the market's fee schedule)
edge_net   = edge_gross - fee_yes - fee_no - slippage_buffer
```

On a fee-free market with the default 0.003 slippage buffer, that is a net edge of 0.027 per bundle. PolyArb only acts when both the gross and the net edge clear configurable thresholds, and when the order book has enough depth at those prices to fill the full trade size on both sides.

---

## Features

- **Market scanner.** Pulls active markets from the Gamma API, filters them by volume, end date and a blacklist, then fetches YES/NO order books from the CLOB in batches and evaluates every market concurrently.
- **Edge calculation net of costs.** Gross edge minus Polymarket's per-market taker fees (read from each market's fee schedule) and a slippage buffer, plus a depth check so a "profitable" price that only has $3 behind it is ignored.
- **Hedged bundle execution.** Buys the same number of YES and NO shares, sending both legs at once as Fill-Or-Kill orders through Polymarket's CLOB V2 client ([`py-clob-client-v2`](https://pypi.org/project/py-clob-client-v2/)).
- **Three operating modes.**
  - `monitor`: scan and log only.
  - `semi_auto`: send a Telegram alert with **Approve / Skip** buttons for each opportunity.
  - `auto`: execute automatically, but only while the bot is **armed**.
- **Risk controls.** Daily loss limit, maximum capital locked, maximum open orders and positions, and maximum trades per day, all checked before every trade. A circuit breaker disarms the bot as soon as one of them is hit, and an unhedged position blocks new trades until you resolve it.
- **Early exit.** A position monitor checks the best bids on open bundles. If selling both sides now beats the entry cost (after fees and slippage) by a set margin, it exits early and frees the capital instead of waiting for the market to resolve.
- **Telegram control panel.** Start/stop the scanner, arm/disarm execution, switch mode, cancel all orders and edit key settings from your phone. Only the configured admin chat ID is accepted.
- **Web dashboard and REST API.** A single-page HTML dashboard served by FastAPI shows status, opportunities, settings and logs.
- **Simulation mode.** Real market data, simulated fills against the live order book. Every trade and alert is tagged `[SIM]`, and no exchange credentials are needed.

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
        EXEC[Trade service<br/>bundle executor]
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
    API -->|approve| EXEC
```

### Scan cycle

Every `SCAN_INTERVAL_SECONDS` the scheduler runs one cycle:

1. **Fetch** up to `MAX_MARKETS_PER_SCAN` active markets from the Gamma API and upsert them into the database.
2. **Filter** out closed, expired, low-volume and blacklisted markets.
3. **Read books.** Collect every YES/NO token ID and fetch all order books in batched requests.
4. **Evaluate** each market in parallel: best asks, gross and net edge, depth at the best price.
5. **Rank** surviving opportunities by net edge and store the top five.
6. **Act** according to the mode: log only (`monitor`), send an Approve / Skip alert on Telegram (`semi_auto`), or execute automatically (`auto` + armed).

A second job, the position monitor, runs at half the scan frequency and looks for early-exit opportunities on open positions.

### Execution

Every trade goes through a single entry point, `bot/execution_engine/trade_service.py`, whether it was triggered by the scheduler in `auto` mode, by the **Approve** button on Telegram or by the REST API. That keeps the checks and bookkeeping identical everywhere:

1. **Risk checks.** The circuit breaker and pre-trade limits run first (daily loss, capital locked including this trade, open orders, open positions, trades today, no unhedged position outstanding). Executions are serialised, so two bundles can never pass the checks at the same time.
2. **Sizing.** Both legs get the **same share count** N, sized so that `N × (ask_yes + ask_no + fees)` fits in `TRADE_SIZE_USDC`. Equal shares are what make the payout a guaranteed N at resolution, whichever side wins.
3. **Parallel Fill-Or-Kill legs.** YES and NO are sent at the same moment as FOK orders. Each leg either fills completely at the quoted price or better, or not at all, so there are no resting orders to babysit.
4. **Outcome.**
   - Both filled: a hedged position is stored and the capital is counted as locked.
   - Both killed: nothing happened, the opportunity is marked as failed.
   - A leg's outcome is unknown (timeout, connection error, 5xx): it is **not** treated as "nothing happened". The bundle is handled like the next case and the alert tells you to check your account on Polymarket.
   - Only one filled: the position is stored as **`unhedged`**, the bot disarms itself, you get a Telegram alert, and new trades stay blocked until you close or hedge it by hand and mark it handled with `/resolve`.

The CLOB client is blocking, so execution runs in a worker thread and never stalls the scanner, Telegram or the API.

---

## Tech stack

| Layer | Tools |
|---|---|
| Language | Python 3.11+ |
| Exchange | Polymarket Gamma API, CLOB V2 API, `py-clob-client-v2`, `web3` (Polygon) |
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
git clone https://github.com/Fog-coder/polyarb.git
cd polyarb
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

Live trading needs a Polymarket account funded with pUSD (the collateral used by CLOB V2) and L2 API credentials.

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
| `MIN_EDGE_NET` | `0.020` | Minimum edge after taker fees and slippage buffer |
| `SLIPPAGE_BUFFER` | `0.003` | Extra safety margin per bundle, on top of fees |
| `MIN_MARKET_VOLUME_USD` | `5000` | Skip thinner markets |
| `TRADE_SIZE_USDC` | `50` | Budget per bundle in pUSD, fees included |
| `MAX_OPEN_ORDERS` | `3` | Risk limit |
| `MAX_OPEN_POSITIONS` | `5` | Risk limit |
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
| `/status` | Running state, armed state, mode, open positions, capital locked, daily PnL, trades today, unhedged warning |
| `/startbot` / `/stopbot` | Start or stop the background scanner |
| `/arm` / `/disarm` | Allow or block order execution (scanning continues either way) |
| `/mode` | Switch between `monitor`, `semi_auto` and `auto` |
| `/cancelall` | Cancel every open order on the exchange |
| `/resolve` | List unhedged positions; `/resolve <id>` marks one as handled |

In `semi_auto` mode each opportunity arrives as a message with **Approve** and **Skip** buttons (tagged `[SIM]` in simulation). In `monitor` mode nothing is sent; opportunities are only logged.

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
| `POST` | `/positions/{id}/resolve` | Mark an unhedged position as handled |
| `GET` | `/logs` | Event log |
| `GET` | `/settings` | Current configuration |
| `POST` | `/bot/start`, `/bot/stop` | Start or stop the scanner |
| `POST` | `/bot/arm`, `/bot/disarm` | Allow or block execution |

The API has no authentication and allows all CORS origins. Run it on `localhost` or behind a private network; do not expose port 8000 to the internet.

---

## Project structure

```
polyarb/
├── bot/
│   ├── scheduler.py            # scan cycle and position-monitor jobs
│   ├── scanner/                # Gamma market fetcher, CLOB order books, edge math, position monitor
│   ├── opportunity_engine/     # filters, ranking, blacklist
│   ├── execution_engine/       # trade service (single entry point), order manager, bundle and exit executors, hedge guard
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
├── docs/                       # architecture, user guide, early-exit logic
└── run_all.py                  # starts API + Telegram bot
```

---

## Limitations and risks

Honest notes, because arbitrage bots are easy to oversell.

- **Opportunities are rare and short-lived.** Polymarket's books are watched by faster, better-capitalised bots. A 2–3% gap on a liquid market usually closes in well under a second. Polling every few seconds over HTTP will miss most of them; a competitive version would need WebSocket feeds and co-located infrastructure.
- **Legging risk.** The two legs are separate orders on separate books. Sending them in parallel as Fill-Or-Kill makes a one-sided fill unlikely, not impossible. When it happens you hold a directional position until you deal with it; the bot stops and alerts you, but it does not unwind for you.
- **Fees can change.** Taker fees are read from each market's fee schedule and the formula follows Polymarket's current documentation. If Polymarket changes how fees work, the net edge will be wrong until the code is updated.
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

## Further reading

- [Architecture](docs/architecture.md): components, data flow, edge model and execution design
- [User guide](docs/user-guide.md): day-to-day operation, modes, Telegram, troubleshooting
- [Early exit](docs/early-exit.md): when and how open positions are sold before resolution

## License

[MIT](LICENSE)

## Disclaimer

This software is provided for educational purposes only. It is not financial advice, and nothing here suggests it will make money. Trading on prediction markets involves real risk of loss. You are responsible for your own keys, funds and compliance with local law. Use it at your own risk.
