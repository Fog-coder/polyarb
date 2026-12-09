# Architecture

This document goes one level deeper than the [README](../README.md): how the components are split, how data moves between them, and why execution is built the way it is.

## Components

PolyArb runs as one Python process (`run_all.py`) with two threads: the FastAPI server and the Telegram bot. The scanner and the position monitor are APScheduler jobs started on demand from either interface.

| Layer | Where | Responsibility |
|---|---|---|
| State and persistence | `backend/` | SQLite via SQLAlchemy (markets, opportunities, orders, positions, logs) and an in-memory `BotState` (running, armed, mode, PnL, capital locked, counters). `BotState` is re-synced from the database, so it survives restarts. |
| Scanner | `bot/scanner/`, `bot/opportunity_engine/` | Fetch markets from the Gamma API, filter them, read order books from the CLOB in batches, compute edge net of fees, check depth, rank. |
| Execution and risk | `bot/execution_engine/`, `bot/risk/` | One trade service that runs the risk checks, sizes the bundle, sends both legs and records the result. A circuit breaker that disarms the bot. |
| Interfaces | `tg_bot/`, `frontend/`, `backend/api/` | Telegram commands and alerts, the HTML dashboard and the REST API. All of them read the same `BotState` and call the same trade service. |

## Data flow

1. **Scan.** Every `SCAN_INTERVAL_SECONDS` the scheduler fetches up to `MAX_MARKETS_PER_SCAN` active markets and upserts them into the database.
2. **Filter.** Markets are dropped if they are closed, have no order book, are not a two-token YES/NO market, trade below `MIN_MARKET_VOLUME_USD`, are blacklisted, or end too soon.
3. **Read books.** All YES and NO token IDs are collected and the order books are fetched in batched requests rather than one call per market.
4. **Evaluate.** For each market: best asks, gross edge, taker fees from the market's fee schedule, slippage buffer, net edge, then depth at the best ask on both sides.
5. **Rank and store.** Opportunities are sorted by net edge and the top five are saved as `detected`.
6. **Act by mode.**
   - `monitor`: log only.
   - `semi_auto`: Telegram alert with **Approve** / **Skip**. Approving calls the trade service.
   - `auto`: if the bot is armed, call the trade service directly.

## Edge model

For a binary market, one YES share plus one NO share always redeem for 1 pUSD. With best asks `p_yes` and `p_no`:

```
edge_gross = 1 - (p_yes + p_no)
fee(p)     = rate * (p * (1 - p)) ** exponent          # Polymarket taker fee per share
edge_net   = edge_gross - fee(p_yes) - fee(p_no) - SLIPPAGE_BUFFER
```

`rate` and `exponent` come from each market's `feeSchedule` in the Gamma API; fee-free markets have a rate of zero. Makers pay no fee, but the bot always takes liquidity, so it always pays the taker fee.

## Execution

All trades go through `bot/execution_engine/trade_service.py`, whatever triggered them.

1. **Lock.** Executions are serialised with a lock, so two bundles cannot pass the risk checks at the same time.
2. **Risk checks.** Circuit breaker and pre-trade limits: daily loss, capital locked including this trade, open orders, open positions, trades today, and no unhedged position outstanding. Any failure disarms the bot.
3. **Sizing.** `N = floor(TRADE_SIZE_USDC / (p_yes + p_no + fees), 2 decimals)` shares on **each** leg. Equal share counts are what make the payout N whichever side wins.
4. **Send.** Both legs go out in parallel as Fill-Or-Kill limit orders at the quoted asks.
5. **Record.**

   | YES | NO | Result |
   |---|---|---|
   | filled | filled | Position `open`, capital locked, opportunity `bundle_complete` |
   | killed | killed | Nothing held, opportunity marked failed |
   | filled | killed (or the reverse) | Position `unhedged`, opportunity `partial_fill`, bot disarmed, Telegram alert, new trades blocked until marked handled with `/resolve` |

The CLOB client is synchronous, so execution runs in a worker thread (`asyncio.to_thread`) and never blocks the scheduler, Telegram or the API.

### Why parallel Fill-Or-Kill

An earlier version placed the YES leg, waited for it to fill, then placed the NO leg. That left a window of several seconds where the position was one-sided, and a resting limit order could fill partially. Sending both legs at once as FOK orders removes resting orders and partial fills entirely. The only failure left is one leg filling while the other is killed, which is rare and is handled explicitly.

## Simulation

With `SIMULATION=true` the order manager never talks to the exchange. A simulated FOK order fills only if the live order book has enough depth at the requested price, so simulated results are closer to what would really happen than an always-fill mock. Every simulated trade and alert is tagged `[SIM]`.

## Safety

- **Admin-only Telegram.** Every command and button checks the chat ID against `TELEGRAM_ADMIN_CHAT_ID`.
- **Cancel all.** `/cancelall` (or the dashboard button) cancels every open order on the exchange and updates the database.
- **Runtime settings.** Scan interval, minimum net edge, markets per scan and trade size can be changed from Telegram; changes are applied immediately and written back to `.env`.
- **Local API.** The REST API has no authentication. Keep it on `localhost` or a private network.
