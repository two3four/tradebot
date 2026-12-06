# Cent-account live test ($200)

Goal: find out whether the fast profile makes money with **real fills**. You chose **4.5% risk per trade**, aiming for about $5 a day. At that level the backtest made about +189% in 100 days (about $5.25 per weekday on average), with a worst drop of about -26% and a worst day of about -$62. If the strategy doesn't hold up live, a 20% chance was simulated of ending below $100. The live test checks that before more money goes in.

## 1. Open the account
1. In the Exness Personal Area, choose **Open new account → Standard Cent**.
2. **Pick MetaTrader 5 as the platform.** The bot only works with MT5.
3. Deposit $200. It will show as **20,000 USC**.

## 2. Connect MT5
1. In MT5, go to **File → Login to Trade Account** and log in to the **cent** account (server Exness-MT5Real50).
2. Check that the gold symbol in Market Watch is `XAUUSDc`. If it's named differently, the bot picks the right one automatically and logs it.
3. **Optional:** go to **Tools → Options → Charts** and set Max bars in chart to **Unlimited**, then restart MT5. That allows a longer backtest later.

## 3. Dry run (1–2 days)
```
python bot.py --config config_cent.toml --dry-run
```
- The log should say `Cent account detected (USC)`.
- Signals should appear only between 12:00 and 18:00 UTC on weekdays. Expect about 2 a day, and none on quiet days.
- At 4.5% risk on 20,000 USC, lot sizes in the log should be roughly 0.7–1.6. Until the deposit arrives, signals show "Risk too small" instead.

## 4. Live test (4–6 weeks)
1. Turn on **Algo Trading** in MT5. The button turns green.
2. Run the bot:
   ```
   python bot.py --config config_cent.toml
   ```
3. Leave the PC on and awake from 12:00 to 18:00 UTC on weekdays. The bot only trades while it's running.
4. **Don't change the settings during the test.** Otherwise the results can't be compared with the backtest.

## 5. Judge the result
After about 60 or more trades, compare against the backtest:

| Check | Backtest (4.5% risk) | Pass if live is… |
|---|---|---|
| Trades per day | about 2.2 | 1.5–3 |
| Win rate | about 53% | 45% or higher |
| Profit factor | 1.40 | above 1.1 |
| Max drawdown | about 26% | under 40% |

- **Passed:** think about adding money slowly, without raising the risk further.
- **Failed:** stop, then retune on newer data (`tune.py`) before trying again.

**Automatic stop:** the bot stops opening trades if the account falls below **10,000 USC ($100)**. If that happens, stop and review before restarting.

The daily loss limit is 18%: the bot stops for the day after about 4 full losses.
