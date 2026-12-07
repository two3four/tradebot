"""Remote control through a PRIVATE GitHub repo (runs inside dashboard.py as a background thread).

    laptop  --status.json every 10 s (if changed, else 60 s)-->  private repo  <--commands.json--  phone page

The phone page (docs/control.html on github.io) reads status.json and appends Start/Stop commands to
commands.json. This thread picks new commands up within ~5 s and runs them through the dashboard.
Needs a fine-grained GitHub token (this repo only, Contents read/write) in github_token.txt - never committed.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO = "two3four/tradebot-live"
API = f"https://api.github.com/repos/{REPO}/contents/"
# GitHub allows ~500 file saves an hour -> one status save every 8 s at most; command checks use ETags (free)
STATUS_EVERY, HEARTBEAT_EVERY, COMMANDS_EVERY = 8, 60, 2
MAX_COMMAND_AGE = 10 * 60                     # ignore commands older than 10 min (e.g. laptop was off)
log = logging.getLogger("github_sync")


class GitHubSync:
    def __init__(self, here: Path, status_of, start, stop, bots: dict):
        self.here, self.status_of, self.start, self.stop, self.bots = here, status_of, start, stop, bots
        self.token = (here / "github_token.txt").read_text(encoding="utf-8").strip()
        self.status_sha = None
        self.cmd_etag = None
        self.done_file = here / "github_sync_done.json"
        self.done = json.loads(self.done_file.read_text()) if self.done_file.exists() else []
        self.results: list[dict] = []
        self.last_payload = None
        self.last_put = 0.0
        self.last_error = ""
        self.history: dict = {}
        self.history_at = 0.0
        self.backoff_until = 0.0

    # ------------------------------------------------------------ GitHub API
    def _req(self, method: str, name: str, body: dict | None = None, etag: str | None = None):
        req = urllib.request.Request(API + name, method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "tradebot-dashboard")
        if etag:
            req.add_header("If-None-Match", etag)     # 304 replies don't count against the rate limit
        try:
            with urllib.request.urlopen(req, timeout=15) as r:
                return r.status, json.loads(r.read() or b"null"), r.headers.get("ETag")
        except urllib.error.HTTPError as e:
            return e.code, None, None

    # ------------------------------------------------------------ trade history (straight from MT5)
    def _history(self) -> dict:
        """Last 7 days of closed trades per bot magic number, refreshed every 30 s."""
        if time.time() - self.history_at < 30:
            return self.history
        self.history_at = time.time()
        try:
            import MetaTrader5 as mt5
            from datetime import datetime, timedelta
            if not mt5.initialize():
                return self.history
            deals = mt5.history_deals_get(datetime.now() - timedelta(days=7), datetime.now() + timedelta(days=1)) or []
            opens = {d.position_id: d for d in deals if d.entry == 0}
            out: dict = {}
            for d in deals:
                if d.entry != 1:
                    continue
                o = opens.get(d.position_id)
                out.setdefault(d.magic, []).append({
                    "time": d.time, "side": "BUY" if (o and o.type == 0) else "SELL", "lots": d.volume,
                    "open": o.price if o else None, "close": d.price,
                    "profit": round(d.profit + d.commission + d.swap, 2),
                    "why": "TP" if "tp" in d.comment.lower() else "SL" if "sl" in d.comment.lower() else "closed"})
            self.history = out
        except Exception as e:                         # history is a nice-to-have
            log.debug("history: %s", e)
        return self.history

    # ------------------------------------------------------------ status up
    def _payload(self) -> dict:
        bots = {}
        hist = self._history()
        for key in self.bots:
            s = self.status_of(key)
            st = s.get("status") or {}
            h = hist.get(s.get("magic"), [])
            bots[key] = {
                "history": h[-15:], "week_pnl": round(sum(x["profit"] for x in h), 2), "week_trades": len(h),
                "week_wins": sum(1 for x in h if x["profit"] > 0),
                "title": s["title"], "running": s["running"], "demo_only": s["demo_only"],
                "last_event": st.get("last_event"), "balance": st.get("balance"), "equity": st.get("equity"),
                "today_closed_pnl": st.get("today_closed_pnl"), "today_entries": st.get("today_entries"),
                "floating_pnl": st.get("floating_pnl"), "in_session": st.get("in_session"),
                "spread": st.get("spread"), "symbol": st.get("symbol"), "currency": st.get("currency"), "algo_trading": st.get("algo_trading"),
                "positions": st.get("positions") or [],
                # log tail without the line that names the account number
                "log": [ln for ln in s.get("log", [])[-12:] if not re.search(r"account \d{5,}", ln)],
            }
        acct = next((b for b in bots.values() if b["balance"] is not None and b["running"]), None)
        any_status = next((self.status_of(k).get("status") for k in self.bots if self.status_of(k).get("status")), {}) or {}
        return {"bots": bots, "balance": acct and acct["balance"], "equity": acct and acct["equity"],
                "account_positions": any_status.get("account_positions", []),
                "commands_done": self.results[-20:], "sync_error": self.last_error}

    def push_status(self) -> None:
        p = self._payload()
        now = time.time()
        if p == self.last_payload and now - self.last_put < HEARTBEAT_EVERY:
            return
        body = dict(p, updated=now, updated_text=time.strftime("%Y-%m-%d %H:%M:%S"))
        data = {"message": "status", "content": base64.b64encode(json.dumps(body).encode()).decode()}
        if self.status_sha is None:
            code, j, _ = self._req("GET", "status.json")
            self.status_sha = j.get("sha") if code == 200 and j else None
        if self.status_sha:
            data["sha"] = self.status_sha
        code, j, _ = self._req("PUT", "status.json", data)
        if code in (200, 201):
            self.status_sha = j["content"]["sha"]
            self.last_payload, self.last_put = p, now
            self.last_error = ""
        elif code in (403, 429):                       # GitHub rate limit: pause uploads for 90 s
            self.backoff_until = now + 90
            self.last_error = "GitHub rate limit - pausing uploads 90 s"
            log.warning(self.last_error)
        else:
            self.status_sha = None                     # refetch the sha next time (409/422 = stale sha)
            self.last_error = f"status upload failed (HTTP {code})"
            log.warning(self.last_error)

    # ------------------------------------------------------------ commands down
    def pull_commands(self) -> None:
        code, j, etag = self._req("GET", "commands.json", etag=self.cmd_etag)
        if code == 304 or code == 404:
            return
        if code != 200 or not j:
            self.last_error = f"command check failed (HTTP {code})"
            return
        self.cmd_etag = etag
        try:
            cmds = json.loads(base64.b64decode(j["content"])).get("commands", [])
        except (ValueError, KeyError):
            return
        for c in cmds:
            cid = str(c.get("id", ""))
            if not cid or cid in self.done:
                continue
            self.done.append(cid)
            if time.time() - float(c.get("time", 0)) / 1000 > MAX_COMMAND_AGE:
                result = "ignored (older than 10 min)"
            elif c.get("bot") not in self.bots:
                result = "unknown bot"
            elif c.get("action") == "start":
                result = self.start(c["bot"], True)
            elif c.get("action") == "stop":
                result = self.stop(c["bot"])
            else:
                result = "unknown action"
            log.info("remote command %s %s -> %s", c.get("action"), c.get("bot"), result)
            self.results.append({"id": cid, "bot": c.get("bot"), "action": c.get("action"),
                                 "result": result, "time": time.time()})
            self.last_payload = None                   # push the result right away
        self.done = self.done[-200:]
        self.done_file.write_text(json.dumps(self.done))

    # ------------------------------------------------------------ loop
    def run(self) -> None:
        next_status = 0.0
        while True:
            try:
                self.pull_commands()
                if time.time() >= self.backoff_until and (time.time() >= next_status or self.last_payload is None):
                    self.push_status()
                    next_status = time.time() + STATUS_EVERY
            except Exception as e:                     # never let sync problems touch the bots
                self.last_error = f"sync error: {e}"
                log.warning("github sync: %s", e)
            time.sleep(COMMANDS_EVERY)


def start_sync(here: Path, status_of, start, stop, bots: dict) -> str:
    if not (here / "github_token.txt").exists():
        return "GitHub remote control off (no github_token.txt)"
    s = GitHubSync(here, status_of, start, stop, bots)
    threading.Thread(target=s.run, daemon=True, name="github_sync").start()
    return f"GitHub remote control on ({REPO})"
