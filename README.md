# Tradebot: XAUUSD + BTC scalpers (MetaTrader 5 + Python)

Automated gold and Bitcoin scalping bots for MetaTrader 5, with ATR-based stops, hard risk limits, a local
dashboard and an MT5 chart indicator that shows when a bot is about to trade.

## The bots
| # | Bot | Config | Idea | Test result (0.01 lot) |
|---|---|---|---|---|
| 1 | Gold | `config_cent.toml` | M1 pullbacks in the H1 trend | about +$1 to +$6/day (~100 days) |
| 2 | Bitcoin | `config_btc.toml` | M5 trend pullback, +$0.05 exit | loses (spread > tiny exit) |
| 3 | BTC more trades | `config_btc_active.toml` | looser pullback, +$0.05 exit | loses |
| 4 | BTC range bounce | `config_btc_range.toml` | M5 band bounce, +$0.05 exit | loses |
| 5 | BTC breakout | `config_btc_breakout.toml` | breaks of last-hour high/low | loses in every setting |
| 6 | BTC 1-min range | `config_btc_seconds.toml` | 1-min band poke-and-return, RSI 45/55, stop 2xATR, target 2R, breakeven at 0.5R, Binance heavy-flow filter, max 3 open | about +$12 to +$25/day (2 weeks of ticks - promising, not proven) |

## Chart indicator
`ScalperBots.mq5` (copy to `MQL5/Indicators`, compile, add to a BTC **M1** chart) draws the bot's own bands,
green/red arrows where bot #6 signals BUY/SELL, a "setup forming" countdown, and the bot's live status
(read from `ScalperBots_<magic>.txt`, which the bot writes to MT5's common Files folder).

> **Risk warning:** Scalping gold with leverage can lose money fast. Backtest first, then run
> `--dry-run`, then use a demo account for at least a few weeks before risking real money.
> Nothing here is financial advice.

## Files
| File | What it does |
|---|---|
| `start_dashboard.bat` | Double-click to open the local dashboard (http://127.0.0.1:8765): Gold and BTC tabs, start/stop, settings, logs |
| `dashboard.py` / `dashboard.html` | The dashboard server and page |
| `config_cent.toml` / `config_btc.toml` | Gold and BTC settings for the cent account (set allowed_login to your account number) |
| `config.toml` | All settings: symbol, strategy, risk, session hours |
| `bot.py` | Live trading loop |
| `backtest.py` | Tests the same rules on history |
| `tune.py` | Grid-searches settings in-sample and checks them out-of-sample (`python tune.py --csv data/XAUUSDm_M5.csv --tf M5 --split 2026-07-01`) |
| `strategy.py` | Indicators and entry signals (shared by bot and backtest) |
| `mt5_client.py` | MT5 connection, orders, lot sizing |
| `settings.py` | Config loader, session filter |

## Setup (Windows)
1. Install **MetaTrader 5** from your broker and log in.
2. In MT5, go to **Tools â†’ Options â†’ Expert Advisors** and tick **Allow algorithmic trading**. Make sure the **Algo Trading** button on the toolbar is green.
3. Open **Market Watch**, find your gold symbol's exact name (`XAUUSD`, `XAUUSDm`, `GOLD`â€¦), and put it in `config.toml â†’ [symbol] name`.
4. Set `[session]` hours in **broker server time**. That is the clock in Market Watch, which is often UTC+2/+3.
5. Install the packages:
   ```
   pip install -r requirements.txt
   ```

## Use
```
python backtest.py --days 60      # test on MT5 history (MT5 must be running)
python bot.py --dry-run           # live signals, no orders
python bot.py                     # trade for real
```
Logs go to the console and `bot.log`. Stop the bot with **Ctrl+C**. Open positions keep their broker-side SL/TP after it stops.

## Strategy
- **Trend (M15, closed bars):** long only when close > EMA50 > EMA200, short only on the mirror.
- **Entry (M1):** EMA9/21 aligned with the trend. Price pulls back to EMA9 without closing beyond EMA21, then a candle closes back in the trend direction. RSI must be in range (40â€“70 for longs, 30â€“60 for shorts).
- **Exits:** SL = 1.5 Ã— ATR(14), TP = 1.5 Ã— SL. Move to breakeven at +1R, with optional ATR trailing.
- **Filters:** max spread, ATR band (skips dead markets and news spikes), session hours, Friday cutoff.

## Risk controls
- Position size from `risk_per_trade_pct` of balance, using the broker's own contract math (`order_calc_profit`).
- Daily loss limit counts closed and floating P/L. Once it's hit, the bot stops for the rest of the server day.
- Max trades per day, max open positions, cooldown between entries.
- Only touches positions with its own `magic` number, so your manual trades are safe.
- Does not trade a stale signal on startup. Reconnects automatically if the terminal drops.

## Tuning tips
- Run the backtest across several months and market conditions before changing anything live. Avoid over-fitting to one period.
- Gold spreads widen hard around news (NFP, CPI, FOMC). Consider stopping the bot around those releases. There is no news filter yet.
- Try `entry_timeframe = "M5"` for fewer, cleaner trades.
- Compare `trades.csv` from the backtest with what the bot actually does on demo.
