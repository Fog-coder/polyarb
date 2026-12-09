# User guide

A practical walkthrough for running PolyArb day to day. Installation and configuration are in the [README](../README.md#getting-started).

## Start everything

```bash
python run_all.py
```

This starts the API server and the Telegram bot in one process. The scanner does **not** start on its own; start it from either interface:

- **Dashboard:** open http://localhost:8000/ui/polyarb-dashboard.html and click **Start Scanner**.
- **Telegram:** send `/start` and tap **Start Bot**, or send `/startbot`.

Always open the dashboard through that URL. Opening the HTML file directly from disk shows placeholder data, because the page needs the API.

## Modes and arming

Two independent switches decide what happens when an opportunity is found:

| Mode | Disarmed | Armed |
|---|---|---|
| `monitor` | Logs only | Logs only |
| `semi_auto` | Telegram alert; **Approve** executes | Same |
| `auto` | Logs only | Executes automatically |

Change the mode with `/mode` or `BOT_MODE` in `.env`. Arm with `/arm` or the dashboard button. The circuit breaker can disarm the bot on its own when a risk limit is hit or a position ends up unhedged; check `/status` to see why.

## The dashboard

- **Overview:** wallet balance, capital locked, daily PnL, scan count, and the start / arm / cancel-all controls.
- **Opportunities:** detected opportunities with their edge. In `semi_auto` mode you can approve them from here.
- **Settings:** filters and trading parameters.
- **Logs:** everything the scanner and the executor did, newest first.

## Telegram

| Command | Use |
|---|---|
| `/status` | Health check: running, armed, mode, open positions, capital locked, PnL, trades today |
| `/arm`, `/disarm` | Allow or block execution |
| `/startbot`, `/stopbot` | Start or stop the scanner |
| `/mode` | Switch mode |
| `/cancelall` | Emergency: cancel every open order on the exchange |
| `/resolve` | List unhedged positions; `/resolve <id>` marks one as handled |

The **Settings** menu under `/start` lets you change scan interval, minimum net edge, markets per scan and trade size without restarting.

## If a position becomes unhedged

If only one leg of a trade fills, `/status` shows an unhedged warning and the bot refuses new trades. Open Polymarket, then either buy the missing side (to restore the hedge) or sell the side you hold (to exit). Then tell the bot it has been handled:

1. Send `/resolve` on Telegram to list unhedged positions with their IDs.
2. Send `/resolve <id>` to mark one as handled (or call `POST /positions/{id}/resolve`). Its status becomes `closed_manual` and the lock is lifted.
3. Re-arm with `/arm`. Resolving does not re-arm the bot on its own.

## Troubleshooting

- **No opportunities found.** Normal. Real gaps are rare and closed quickly by faster bots. Lower `MIN_EDGE_NET` in simulation if you just want to see the pipeline work.
- **Telegram does not answer.** Check `TELEGRAM_BOT_TOKEN`, and that `TELEGRAM_ADMIN_CHAT_ID` is your own chat ID. Messages from any other chat are ignored. `python scripts/test_simple.py` sends a test message.
- **Orders rejected in live mode.** Check that the account is funded with pUSD, that the API credentials were generated with `scripts/setup_auth.py`, and that `POLYMARKET_FUNDER_ADDRESS` is your Polymarket proxy wallet.
- **Start from a clean database.** `python scripts/reset_db.py` clears every table.
