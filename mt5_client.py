"""Thin wrapper around the MetaTrader5 Python package."""
from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta

import MetaTrader5 as mt5
import pandas as pd

log = logging.getLogger("mt5")

TF_MAP = {"M1": mt5.TIMEFRAME_M1, "M2": mt5.TIMEFRAME_M2, "M3": mt5.TIMEFRAME_M3,
          "M5": mt5.TIMEFRAME_M5, "M10": mt5.TIMEFRAME_M10, "M15": mt5.TIMEFRAME_M15,
          "M30": mt5.TIMEFRAME_M30, "H1": mt5.TIMEFRAME_H1, "H4": mt5.TIMEFRAME_H4}


def account_allowed(mt5_cfg: dict, acc) -> bool:
    """The bot may trade the account named in allowed_login, or any DEMO account (fake money)."""
    allowed = int(mt5_cfg.get("allowed_login") or 0)
    if not allowed or acc.login == allowed:
        return True
    return bool(mt5_cfg.get("allow_demo_accounts", True)) and acc.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO


def find_symbol(wanted: str) -> str | None:
    """Exness suffixes differ per account type (XAUUSDc cent, XAUUSDm standard/demo). Find this account's one."""
    base = wanted.rstrip("abcdefghijklmnopqrstuvwxyz.")          # XAUUSDc -> XAUUSD, BTCUSDc -> BTCUSD
    names = [s.name for s in (mt5.symbols_get(f"*{base}*") or [])
             if s.name.startswith(base) and "247" not in s.name and not s.name[len(base):].upper().startswith("T")]
    return min(names, key=len) if names else None                 # plain suffix wins over longer variants


CENT_CURRENCIES = ("USC", "EUC", "USX")
MONEY_KEYS = (("risk", "stop_if_equity_below"), ("risk", "daily_profit_target"), ("risk", "close_at_profit"),
              ("paper", "start_balance"))


def is_cent(acc) -> bool:
    return acc.currency.upper() in CENT_CURRENCIES


def _match_money_units(cfg: dict, acc) -> None:
    """Money amounts in a config are in the currency it was written for (cent configs: USC).
    On an account of the other kind (e.g. a USD demo), convert them x100 / /100 so $ limits stay the same."""
    if "_money_orig" not in cfg:   # remember the values as written, so reconnects never convert twice
        cfg["_money_cents"] = bool(cfg["mt5"].get("money_in_cents", cfg["symbol"]["name"].endswith("c")))
        cfg["_money_orig"] = {k: cfg.get(sec, {}).get(k) for sec, k in MONEY_KEYS}
    factor = 1.0
    if cfg["_money_cents"] and not is_cent(acc):
        factor = 0.01
    elif not cfg["_money_cents"] and is_cent(acc):
        factor = 100.0
    for sec, k in MONEY_KEYS:
        v = cfg["_money_orig"][k]
        if v is not None:
            cfg.setdefault(sec, {})[k] = v * factor
    if factor != 1.0:
        log.info("Config money amounts converted for this %s account (x%g): equity floor %s, daily target %s",
                 acc.currency, factor, cfg["risk"].get("stop_if_equity_below"), cfg["risk"].get("daily_profit_target"))


def connect(cfg: dict) -> None:
    c = cfg["mt5"]
    kwargs = {}
    if c.get("login"):
        kwargs.update(login=int(c["login"]), password=c["password"], server=c["server"])
    if c.get("portable"):                     # an MT5 copy started with /portable keeps its data in its own folder
        kwargs["portable"] = True
    ok = mt5.initialize(c["terminal_path"], **kwargs) if c.get("terminal_path") else mt5.initialize(**kwargs)
    if not ok:
        raise RuntimeError(f"MT5 initialize failed: {mt5.last_error()}")
    acc = mt5.account_info()
    if not account_allowed(c, acc):
        mt5.shutdown()
        raise RuntimeError(f"MT5 is logged into REAL account {acc.login}, but this bot is locked to account "
                           f"{c.get('allowed_login')} (demo accounts are also allowed). Log MT5 into the right account.")
    sym = cfg["symbol"]["name"]
    _match_money_units(cfg, acc)
    if not mt5.symbol_select(sym, True):
        found = find_symbol(sym)
        if not found:
            raise RuntimeError(f"Symbol {sym!r} not available. Check the exact name in Market Watch.")
        log.warning("Symbol %r not on this account, using %r instead", sym, found)
        cfg["symbol"]["name"] = sym = found
        mt5.symbol_select(sym, True)
    if is_cent(acc):
        log.info("Cent account detected (%s): balances and P/L are in cents", acc.currency)
    kind = {0: "DEMO", 1: "CONTEST", 2: "REAL"}.get(acc.trade_mode, str(acc.trade_mode))
    log.info("Connected: account %s (%s) %s, balance %.2f %s, leverage 1:%s",
             acc.login, kind, acc.server, acc.balance, acc.currency, acc.leverage)
    if kind == "REAL":
        log.warning("*** LIVE ACCOUNT - real money is at risk ***")
    if not mt5.terminal_info().trade_allowed:
        log.warning("Algo Trading is DISABLED in the terminal - enable the 'Algo Trading' button.")


def ensure_connected(cfg: dict) -> None:
    ti = mt5.terminal_info()
    if ti is None or not ti.connected:
        log.warning("Terminal disconnected, reconnecting...")
        mt5.shutdown()
        connect(cfg)


def rates(symbol: str, tf: str, count: int, start_pos: int = 0) -> pd.DataFrame:
    """Bars as DataFrame. start_pos=1 skips the still-forming bar."""
    r = mt5.copy_rates_from_pos(symbol, TF_MAP[tf], start_pos, count)
    if r is None or len(r) == 0:
        raise RuntimeError(f"No rates for {symbol} {tf}: {mt5.last_error()}")
    df = pd.DataFrame(r)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    return df


def rates_range(symbol: str, tf: str, days: int) -> pd.DataFrame:
    end = datetime.now() + timedelta(days=1)
    r = mt5.copy_rates_range(symbol, TF_MAP[tf], end - timedelta(days=days + 1), end)
    if r is None or len(r) == 0:
        raise RuntimeError(f"No history for {symbol} {tf}: {mt5.last_error()}. "
                           "Scroll the chart back in MT5 or raise 'Max bars in chart'.")
    df = pd.DataFrame(r)
    df["time"] = pd.to_datetime(df["time"], unit="s")
    return df


def server_now(symbol: str) -> datetime:
    """Current broker server time (from the latest tick)."""
    return pd.to_datetime(mt5.symbol_info_tick(symbol).time, unit="s").to_pydatetime()


def is_demo(acc=None) -> bool:
    acc = acc or mt5.account_info()
    return acc is not None and acc.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO


def calc_lots(symbol: str, order_type: int, entry: float, sl: float, risk_money: float,
              allow_min_lot: bool = False) -> float:
    """Lot size so that hitting SL loses ~risk_money. Returns 0 if even min lot is too risky,
    unless allow_min_lot (demo accounts only), which then trades the minimum lot anyway."""
    info = mt5.symbol_info(symbol)
    loss_1lot = mt5.order_calc_profit(order_type, symbol, 1.0, entry, sl)
    if loss_1lot is None:                       # first call after connect can fail while symbol data loads
        mt5.symbol_select(symbol, True)
        loss_1lot = mt5.order_calc_profit(order_type, symbol, 1.0, entry, sl)
    if loss_1lot is None or loss_1lot >= 0:
        log.error("order_calc_profit failed: %s", mt5.last_error())
        return 0.0
    raw = risk_money / abs(loss_1lot)
    step = info.volume_step
    lots = math.floor(raw / step) * step
    lots = min(lots, info.volume_max)
    if lots < info.volume_min and allow_min_lot:
        log.info("Risk %.2f is below the min lot's %.2f - DEMO account, so trading min lot %.2f anyway",
                 risk_money, abs(loss_1lot) * info.volume_min, info.volume_min)
        return info.volume_min
    if lots < info.volume_min:
        log.info("Risk %.2f too small for min lot %.2f (needs %.2f per lot) - skipping",
                 risk_money, info.volume_min, abs(loss_1lot))
        return 0.0
    return round(lots, 8)


def _filling_candidates(symbol: str) -> list[int]:
    fm = mt5.symbol_info(symbol).filling_mode
    out = []
    if fm & 1:
        out.append(mt5.ORDER_FILLING_FOK)
    if fm & 2:
        out.append(mt5.ORDER_FILLING_IOC)
    out.append(mt5.ORDER_FILLING_RETURN)
    return out


def send(request: dict):
    """order_send that retries with other filling modes if the broker rejects one."""
    result = None
    for filling in _filling_candidates(request["symbol"]):
        request["type_filling"] = filling
        result = mt5.order_send(request)
        if result is None:
            log.error("order_send returned None: %s", mt5.last_error())
            return None
        if result.retcode != mt5.TRADE_RETCODE_INVALID_FILL:
            break
    return result


def open_market(symbol: str, direction: int, lots: float, sl: float, tp: float,
                magic: int, deviation: int, comment: str = "xau-scalper"):
    tick = mt5.symbol_info_tick(symbol)
    req = {
        "action": mt5.TRADE_ACTION_DEAL, "symbol": symbol, "volume": lots,
        "type": mt5.ORDER_TYPE_BUY if direction == 1 else mt5.ORDER_TYPE_SELL,
        "price": tick.ask if direction == 1 else tick.bid,
        "sl": sl, "tp": tp, "deviation": deviation, "magic": magic,
        "comment": comment, "type_time": mt5.ORDER_TIME_GTC,
    }
    return send(req)


def modify_sl(position, new_sl: float):
    return mt5.order_send({"action": mt5.TRADE_ACTION_SLTP, "symbol": position.symbol,
                           "position": position.ticket, "sl": new_sl, "tp": position.tp})


def close_position(position, deviation: int):
    tick = mt5.symbol_info_tick(position.symbol)
    is_buy = position.type == mt5.POSITION_TYPE_BUY
    req = {
        "action": mt5.TRADE_ACTION_DEAL, "symbol": position.symbol, "volume": position.volume,
        "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
        "position": position.ticket, "price": tick.bid if is_buy else tick.ask,
        "deviation": deviation, "magic": position.magic, "comment": "xau-scalper close",
        "type_time": mt5.ORDER_TIME_GTC,
    }
    return send(req)


def my_positions(symbol: str, magic: int) -> list:
    return [p for p in (mt5.positions_get(symbol=symbol) or []) if p.magic == magic]


def today_stats(magic: int, server_midnight: datetime) -> tuple[float, int, datetime | None]:
    """(closed P/L incl. costs, number of entries, last entry time) for this bot today (server time)."""
    now = datetime.now()
    deals = mt5.history_deals_get(now - timedelta(days=3), now + timedelta(days=2)) or []
    cutoff = server_midnight.timestamp() if server_midnight.tzinfo else \
        (server_midnight - datetime(1970, 1, 1)).total_seconds()
    pnl, entries, last_entry = 0.0, 0, None
    for d in deals:
        if d.magic != magic or d.time < cutoff:
            continue
        pnl += d.profit + d.commission + d.swap + d.fee
        if d.entry == mt5.DEAL_ENTRY_IN:
            entries += 1
            t = pd.to_datetime(d.time, unit="s").to_pydatetime()
            last_entry = t if last_entry is None or t > last_entry else last_entry
    return pnl, entries, last_entry
