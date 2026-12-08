"""Local web dashboard for the gold and BTC bots.

    python dashboard.py        # then open http://127.0.0.1:8765

Starts/stops each bot as a background process, shows live status from the JSON file each bot
writes, edits the main risk settings, and tails the logs. Only listens on 127.0.0.1 (this PC).
"""
from __future__ import annotations

import atexit
import json
import re
import subprocess
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORT = 8765
CENT = 100  # both configs are for the Exness cent account: 1 USD = 100 USC

BOTS = {
    "gold": {"title": "#1 Gold (XAUUSD)", "config": "config_cent.toml", "log": "bot.log", "status": "status_gold.json"},
    "btc": {"title": "#2 Bitcoin (BTCUSD)", "config": "config_btc.toml", "log": "bot_btc.log", "status": "status_btc.json"},
    "btc_active": {"title": "#3 Bitcoin - more trades", "config": "config_btc_active.toml",
                   "log": "bot_btc_active.log", "status": "status_btc_active.json", "demo_only": True},
    "btc_range": {"title": "#4 Bitcoin - range bounce", "config": "config_btc_range.toml",
                  "log": "bot_btc_range.log", "status": "status_btc_range.json", "demo_only": True},
    "btc_breakout": {"title": "#5 Bitcoin - breakout", "config": "config_btc_breakout.toml",
                     "log": "bot_btc_breakout.log", "status": "status_btc_breakout.json", "demo_only": True},
    "btc_seconds": {"title": "#6 Bitcoin - 1-min range (tuned)", "config": "config_btc_seconds.toml",
                    "log": "bot_btc_seconds.log", "status": "status_btc_seconds.json", "demo_only": True},
    "gold_fade": {"title": "#7 Gold - fade big candle (M1, 12-18 UTC)", "config": "config_gold_fade.toml",
                  "log": "bot_gold_fade.log", "status": "status_gold_fade.json"},
    "gold_insidebar": {"title": "#8 Gold - inside-bar break (M5, all day)", "config": "config_gold_insidebar.toml",
                       "log": "bot_gold_insidebar.log", "status": "status_gold_insidebar.json"},
    "gold_micro": {"title": "#10 Gold - micro-pullback (1s, 12-16 UTC, DEMO)", "config": "config_gold_micro.toml",
                   "log": "bot_gold_micro.log", "status": "status_gold_micro.json", "demo_only": True},
    "gold_fib": {"title": "#11 Gold - Fibonacci pullback (M1, all day)", "config": "config_gold_fib.toml",
                 "log": "bot_gold_fib.log", "status": "status_gold_fib.json"},
    "gold_fib_demo": {"title": "#11 DEMO - Fibonacci pullback (M1, all day)", "config": "config_gold_fib_demo.toml",
                      "log": "bot_gold_fib_demo.log", "status": "status_gold_fib_demo.json", "demo_only": True},
    "gold_micro_real": {"title": "#10 REAL - micro-pullback (1s, 12-16 UTC = 5-9 PM PKT)", "config": "config_gold_micro_real.toml",
                        "log": "bot_gold_micro_real.log", "status": "status_gold_micro_real.json"},
    "gold_burst": {"title": "#12 DEMO - activity-pump scalper (1s, all day)", "config": "config_gold_burst_demo.toml",
                   "log": "bot_gold_burst.log", "status": "status_gold_burst.json", "demo_only": True},
}
SETTINGS = {  # dashboard field -> (config key, multiplier from dashboard units to config units)
    "risk_pct": ("risk_per_trade_pct", 1),
    "max_daily_loss_pct": ("max_daily_loss_pct", 1),
    "daily_target_usd": ("daily_profit_target", CENT),
    "equity_floor_usd": ("stop_if_equity_below", CENT),
}
procs: dict[str, subprocess.Popen] = {}
KEEP_FILE = HERE / "keep_running.json"      # bots to keep running (restarted after a crash or reboot)


def keep_list() -> list[str]:
    try:
        return [k for k in json.loads(KEEP_FILE.read_text(encoding="utf-8")) if k in BOTS]
    except (OSError, ValueError):
        return []


def set_keep(key: str, on: bool) -> None:
    k = set(keep_list())
    k.add(key) if on else k.discard(key)
    KEEP_FILE.write_text(json.dumps(sorted(k)), encoding="utf-8")


# ---------------------------------------------------------------- config helpers
def read_risk(cfg_path: Path) -> dict:
    text = cfg_path.read_text(encoding="utf-8-sig")
    out = {}
    for field, (key, mult) in SETTINGS.items():
        m = re.search(rf"^{key}\s*=\s*([0-9.]+)", text, re.M)
        out[field] = round(float(m.group(1)) / mult, 4) if m else 0.0
    return out


def write_risk(cfg_path: Path, values: dict) -> None:
    text = cfg_path.read_text(encoding="utf-8-sig")
    for field, raw in values.items():
        if field not in SETTINGS:
            continue
        key, mult = SETTINGS[field]
        val = float(raw)
        if val < 0 or (field == "risk_pct" and not 0 < val <= 20):
            raise ValueError(f"{field} out of range")
        num = f"{val * mult:g}"
        if re.search(rf"^{key}\s*=", text, re.M):
            text = re.sub(rf"^({key}\s*=\s*)[0-9.]+", rf"\g<1>{num}", text, count=1, flags=re.M)
        else:  # add missing keys right after the risk-per-trade line
            text = re.sub(r"^(risk_per_trade_pct\s*=.*)$", rf"\1\n{key} = {num}", text, count=1, flags=re.M)
    cfg_path.write_text(text, encoding="utf-8")


def tail(path: Path, n: int = 60) -> list[str]:
    if not path.exists():
        return []
    with open(path, "rb") as f:
        f.seek(0, 2)
        size = f.tell()
        f.seek(max(0, size - 20000))
        lines = f.read().decode("utf-8", "replace").splitlines()
    return lines[-n:]


# ---------------------------------------------------------------- bot processes
def pid_alive(pid) -> bool:
    """True if a process with this id is still running (Windows: OpenProcess + exit code check)."""
    if not pid:
        return False
    if sys.platform != "win32":
        try:
            import os
            os.kill(int(pid), 0)
            return True
        except OSError:
            return False
    import ctypes
    k32 = ctypes.windll.kernel32
    h = k32.OpenProcess(0x1000, False, int(pid))          # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return False
    code = ctypes.c_ulong()
    ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
    k32.CloseHandle(h)
    return bool(ok) and code.value == 259                # STILL_ACTIVE


def kill_pid(pid) -> None:
    import os, signal
    os.kill(int(pid), signal.SIGTERM)                    # TerminateProcess on Windows


def status_of(key: str) -> dict:
    b = BOTS[key]
    st_path = HERE / b["status"]
    status = None
    if st_path.exists():
        try:
            status = json.loads(st_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            status = None
    age = time.time() - status["updated"] if status else None
    p = procs.get(key)
    managed = p is not None and p.poll() is None
    m = re.search(r"^magic\s*=\s*(\d+)", (HERE / b["config"]).read_text(encoding="utf-8-sig"), re.M)
    return {
        "title": b["title"],
        "magic": int(m.group(1)) if m else None,
        "demo_only": b.get("demo_only", False),
        "managed": managed,
        # a bot started elsewhere (or before a dashboard restart) counts only if its process is really alive
        "running": managed or (pid_alive(status.get("pid")) if status and status.get("pid")
                               else age is not None and age < 20),
        "status": status, "status_age": age,
        "settings": read_risk(HERE / b["config"]),
        "log": tail(HERE / b["log"]),
    }


def start(key: str, live: bool) -> str:
    b = BOTS[key]
    st = status_of(key)   # demo-only bots refuse real accounts themselves (bot.py exits)
    if st["running"]:
        return "already running"
    cmd = [sys.executable, str(HERE / "bot.py"), "--config", b["config"], "--log", b["log"], "--status", b["status"]]
    if not live:
        cmd.append("--dry-run")
    crash_log = open(HERE / b["log"].replace(".log", "_crash.log"), "a", encoding="utf-8")  # unexpected errors
    procs[key] = subprocess.Popen(cmd, cwd=HERE, stdout=subprocess.DEVNULL, stderr=crash_log,
                                  creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if live:
        set_keep(key, True)
    return "started " + ("LIVE" if live else "dry run")


def stop(key: str) -> str:
    set_keep(key, False)                    # a deliberate stop: don't bring it back
    p = procs.get(key)
    if p is not None and p.poll() is None:
        p.terminate()
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
    else:   # started elsewhere or before a dashboard restart: stop it by the process id it reports
        st = status_of(key)["status"] or {}
        pid = st.get("pid")
        if not pid_alive(pid):
            (HERE / BOTS[key]["status"]).unlink(missing_ok=True)
            return "not running"
        kill_pid(pid)
    with open(HERE / BOTS[key]["log"], "a", encoding="utf-8") as f:   # leave a trace of who stopped it
        f.write(time.strftime("%Y-%m-%d %H:%M:%S") + ",000 INFO    dashboard: Stopped from the dashboard\n")
    (HERE / BOTS[key]["status"]).unlink(missing_ok=True)
    return "stopped (open trades keep their broker-side SL/TP)"


def watchdog() -> None:
    """Every 60 s: any bot on the keep list that isn't running gets started again (LIVE)."""
    while True:
        for key in keep_list():
            try:
                if not status_of(key)["running"]:
                    msg = start(key, True)
                    with open(HERE / BOTS[key]["log"], "a", encoding="utf-8") as f:
                        f.write(time.strftime("%Y-%m-%d %H:%M:%S") + f",000 INFO    dashboard: watchdog restart -> {msg}\n")
            except Exception as e:
                print("watchdog:", e)
        time.sleep(60)


@atexit.register
def _stop_all() -> None:
    for p in procs.values():
        if p.poll() is None:
            p.terminate()


# ---------------------------------------------------------------- login
AUTH_FILE = HERE / "dashboard_auth.json"     # salted password hash - never committed (see .gitignore)
SESSION_DAYS = 30
sessions: dict[str, float] = {}             # token -> expiry
fails: list[float] = []                     # times of recent wrong passwords (all clients together)
MAX_FAILS, LOCK_SECONDS = 5, 15 * 60


def set_password(pw: str) -> None:
    import hashlib, os
    salt = os.urandom(16)
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt, 200_000)
    AUTH_FILE.write_text(json.dumps({"salt": salt.hex(), "hash": h.hex()}), encoding="utf-8")


def check_password(pw: str) -> bool:
    import hashlib, hmac
    if not AUTH_FILE.exists():
        return False
    a = json.loads(AUTH_FILE.read_text(encoding="utf-8"))
    h = hashlib.pbkdf2_hmac("sha256", pw.encode(), bytes.fromhex(a["salt"]), 200_000)
    return hmac.compare_digest(h.hex(), a["hash"])


def locked_for() -> int:
    now = time.time()
    fails[:] = [t for t in fails if now - t < LOCK_SECONDS]
    return int(LOCK_SECONDS - (now - fails[0])) if len(fails) >= MAX_FAILS else 0


LOGIN_PAGE = """<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Scalper Dashboard - sign in</title><style>
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#0e1117;color:#e6edf3;font:16px system-ui,sans-serif}
form{background:#161b22;border:1px solid #2a313c;border-radius:12px;padding:28px;width:300px}
h1{font-size:1.2rem;margin:0 0 16px}input{width:100%;box-sizing:border-box;padding:12px;border-radius:8px;border:1px solid #2a313c;background:#0e1117;color:#e6edf3;font-size:1.1rem}
button{margin-top:12px;width:100%;padding:12px;border:0;border-radius:8px;background:#238636;color:#fff;font-size:1rem}
p{color:#f85149;min-height:1.2em;margin:10px 0 0;font-size:.9rem}</style></head><body>
<form method="post" action="/login"><h1>Scalper Dashboard</h1>
<input type="password" name="password" placeholder="Password" autofocus inputmode="numeric" autocomplete="current-password">
<button type="submit">Sign in</button><p>%MSG%</p></form></body></html>"""


# ---------------------------------------------------------------- HTTP
class Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, body: bytes, ctype: str, headers: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, obj, code: int = 200) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def _token(self) -> str | None:
        for part in (self.headers.get("Cookie") or "").split(";"):
            k, _, v = part.strip().partition("=")
            if k == "sb_session":
                return v
        return None

    def _authed(self) -> bool:
        t = self._token()
        exp = sessions.get(t) if t else None
        if exp and exp > time.time():
            return True
        sessions.pop(t, None)
        return False

    def _login_page(self, msg: str = "", code: int = 200) -> None:
        self._send(code, LOGIN_PAGE.replace("%MSG%", msg).encode(), "text/html; charset=utf-8")

    def _same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if origin is None:
            return True
        host = self.headers.get("X-Forwarded-Host") or self.headers.get("Host") or ""
        return origin in (f"http://{host}", f"https://{host}")   # blocks other websites from driving the bots

    def do_GET(self):
        path = self.path.split("?")[0]
        if path == "/login":
            return self._login_page()
        if path == "/logout":
            sessions.pop(self._token(), None)
            return self._send(302, b"", "text/plain", {"Location": "/login", "Set-Cookie": "sb_session=; Max-Age=0; Path=/"})
        if not self._authed():
            if path.startswith("/api/"):
                return self._json({"error": "sign in"}, 401)
            return self._send(302, b"", "text/plain", {"Location": "/login"})
        if path in ("/", "/index.html"):
            self._send(200, (HERE / "dashboard.html").read_bytes(), "text/html; charset=utf-8")
        elif path == "/api/state":
            self._json({k: status_of(k) for k in BOTS})
        else:
            self._send(404, b"not found", "text/plain")

    def do_POST(self):
        if not self._same_origin():
            return self._json({"error": "forbidden origin"}, 403)
        body = self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100_000))
        if self.path == "/login":
            import secrets
            from urllib.parse import parse_qs
            wait = locked_for()
            if wait:
                return self._login_page(f"Too many wrong passwords. Try again in {wait // 60 + 1} min.", 429)
            pw = (parse_qs(body.decode("utf-8", "replace")).get("password") or [""])[0]
            if not check_password(pw):
                fails.append(time.time())
                return self._login_page("Wrong password.", 401)
            fails.clear()
            tok = secrets.token_urlsafe(32)
            sessions[tok] = time.time() + SESSION_DAYS * 86400
            secure = "; Secure" if (self.headers.get("X-Forwarded-Proto") == "https") else ""
            cookie = f"sb_session={tok}; Max-Age={SESSION_DAYS * 86400}; Path=/; HttpOnly; SameSite=Strict{secure}"
            return self._send(302, b"", "text/plain", {"Location": "/", "Set-Cookie": cookie})
        if not self._authed():
            return self._json({"error": "sign in"}, 401)
        try:
            data = json.loads(body or b"{}")
            key = data.get("bot")
            if key not in BOTS:
                return self._json({"error": "unknown bot"}, 400)
            if self.path == "/api/start":
                msg = start(key, bool(data.get("live")))
            elif self.path == "/api/stop":
                msg = stop(key)
            elif self.path == "/api/settings":
                write_risk(HERE / BOTS[key]["config"], data.get("settings", {}))
                msg = "saved - restart the bot to apply"
            else:
                return self._json({"error": "not found"}, 404)
            self._json({"message": msg})
        except Exception as e:  # report problems to the page instead of crashing the server
            self._json({"error": str(e)}, 400)

    def log_message(self, *args):  # keep the console quiet
        pass


def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--set-password":
        set_password(sys.argv[2]); print("password saved"); return
    if not AUTH_FILE.exists():
        print("No password set: run  python dashboard.py --set-password <password>"); return
    import github_sync, threading
    print(github_sync.start_sync(HERE, status_of, start, stop, BOTS))
    if keep_list():
        print("keeping these bots running:", ", ".join(keep_list()))
    threading.Thread(target=lambda: (time.sleep(30), watchdog()), daemon=True, name="watchdog").start()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Dashboard running at http://127.0.0.1:{PORT}  (close this window to stop it and its bots)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
