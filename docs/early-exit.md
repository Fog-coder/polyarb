# Early exit

A hedged bundle pays 1 pUSD per share at resolution, but resolution can be weeks or months away. If the market moves so that selling both sides now pays more than the bundle cost, PolyArb can sell early, take the profit and free the capital for the next trade.

The logic lives in `bot/scanner/position_monitor.py` and `bot/execution_engine/exit_executor.py`.

## When it runs

The position monitor is a scheduler job that runs every `2 × SCAN_INTERVAL_SECONDS`. It only acts when all of these hold:

- `EARLY_EXIT_ENABLED=true`
- the bot is in `auto` mode and armed
- the position is `open` (hedged)

## Exit condition

For each open position with N shares per side and an average cost per bundle `avg_cost`:

```
proceeds = best_bid_yes + best_bid_no - fee(bid_yes) - fee(bid_no) - SLIPPAGE_BUFFER
profit   = proceeds - avg_cost
exit if  profit / avg_cost > MIN_EARLY_EXIT_PROFIT_PERCENT
```

There must also be at least N shares of bid depth at the best bid on both sides.

## Execution

Both sides are sold at once as Fill-Or-Kill orders, the same way bundles are bought.

- **Both sold:** the position is closed, the profit is added to the daily PnL, and a Telegram alert reports it.
- **Only one sold:** the position becomes `unhedged`, the bot disarms, and you get an alert asking for manual action.
- **Neither sold:** nothing changes; the monitor tries again on the next run.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `EARLY_EXIT_ENABLED` | `true` | Turn the monitor on or off |
| `MIN_EARLY_EXIT_PROFIT_PERCENT` | `0.020` | Profit over cost required to exit, after fees and buffer |
| `SLIPPAGE_BUFFER` | `0.003` | Same buffer used on entry |
