"""Angel One SmartAPI — a minimal, READ-ONLY client.

Deliberately implements only: login (PIN + TOTP), profile check, market quotes and daily
candles. There are NO order, modify, cancel or funds endpoints in this file, by design:
the app uses paper trading only.

Secrets (API key, client code, PIN, TOTP secret) come from core.config.get_secret and are
never logged. Error messages are scrubbed before being shown.
"""
from __future__ import annotations

import logging
import time
from datetime import date, datetime, timedelta

import pandas as pd
import requests

from core import state
from core.config import ANGEL_SECRET_NAMES, app_cfg, get_secret
from core.instruments import token_map
from core.market_clock import IST, now_ist
from core.providers.base import PriceHistory, PriceProvider, ProviderError, Quote, TokenExpired

log = logging.getLogger(__name__)

_LOGIN = "/rest/auth/angelbroking/user/v1/loginByPassword"
_PROFILE = "/rest/secure/angelbroking/user/v1/getProfile"
_QUOTE = "/rest/secure/angelbroking/market/v1/quote/"
_CANDLES = "/rest/secure/angelbroking/historical/v1/getCandleData"

_EXPIRED_CODES = {"AG8001", "AG8002", "AG8003", "AB1010", "AB8050", "AB8051"}
_SESSION_KEY = "angel_session"     # stored in per-user state, never on disk


def _cfg() -> dict:
    return app_cfg()["broker"]


def _headers(jwt: str | None = None) -> dict:
    h = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-UserType": "USER",
        "X-SourceID": "WEB",
        "X-ClientLocalIP": "127.0.0.1",
        "X-ClientPublicIP": "127.0.0.1",
        "X-MACAddress": "00:00:00:00:00:00",
        "X-PrivateKey": get_secret("ANGEL_API_KEY") or "",
    }
    if jwt:
        h["Authorization"] = f"Bearer {jwt}"
    return h


def _scrub(text: str) -> str:
    """Remove any secret values from a message before it is shown or logged."""
    for n in ANGEL_SECRET_NAMES:
        v = get_secret(n)
        if v:
            text = text.replace(v, "•••")
    sess = state.get(_SESSION_KEY) or {}
    if sess.get("jwt"):
        text = text.replace(sess["jwt"], "•••")
    return text


# ── session management ───────────────────────────────────────────────────────

def session() -> dict | None:
    return state.get(_SESSION_KEY)


def is_connected() -> bool:
    s = session()
    return bool(s and s.get("jwt") and not s.get("expired"))


def connection_text() -> str:
    s = session()
    if not s:
        return "Not connected"
    if s.get("expired"):
        return "Token expired — click Connect again"
    return f"Connected since {s['login_at']:%H:%M} IST · valid for today's session"


def login() -> tuple[bool, str]:
    """Daily login with client code + PIN + a fresh TOTP. Returns (ok, message)."""
    missing = [n for n in ANGEL_SECRET_NAMES if not get_secret(n)]
    if missing:
        return False, "Broker keys not set. Fill in " + ", ".join(missing) + " in your .env file."
    try:
        import pyotp

        totp = pyotp.TOTP(get_secret("ANGEL_TOTP_SECRET")).now()
    except Exception:
        return False, "ANGEL_TOTP_SECRET doesn't look valid (it should be the text code under the QR)."
    body = {"clientcode": get_secret("ANGEL_CLIENT_CODE"), "password": get_secret("ANGEL_PIN"),
            "totp": totp}
    try:
        r = requests.post(_cfg()["base_url"] + _LOGIN, json=body, headers=_headers(),
                          timeout=_cfg()["timeout_seconds"])
        data = r.json()
    except Exception as e:
        return False, _scrub(f"Could not reach Angel One: {e}")
    if not data.get("status") or not data.get("data"):
        msg = data.get("message") or "Login failed"
        return False, _scrub(f"Angel One refused the login: {msg} ({data.get('errorcode', '')})")
    jwt = str(data["data"]["jwtToken"]).removeprefix("Bearer ").strip()
    state.set(_SESSION_KEY, {"jwt": jwt, "login_at": now_ist(), "expired": False})
    return True, "Connected to Angel One."


def logout() -> None:
    state.set(_SESSION_KEY, None)


def _mark_expired() -> None:
    s = session()
    if s:
        s["expired"] = True
        state.set(_SESSION_KEY, s)


# ── throttled POST ───────────────────────────────────────────────────────────
_last_call: dict[str, float] = {}


def _throttle(kind: str, min_interval: float) -> None:
    wait = _last_call.get(kind, 0) + min_interval - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    _last_call[kind] = time.monotonic()


def _post(endpoint: str, body: dict, kind: str, min_interval: float, retries: int = 3) -> dict:
    if not is_connected():
        raise TokenExpired("Not connected to broker")
    jwt = session()["jwt"]
    for attempt in range(retries):
        _throttle(kind, min_interval)
        try:
            r = requests.post(_cfg()["base_url"] + endpoint, json=body, headers=_headers(jwt),
                              timeout=_cfg()["timeout_seconds"])
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise ProviderError(_scrub(f"Network error: {e}")) from None
            time.sleep(1.5 * (attempt + 1))
            continue
        if r.status_code in (401, 403):
            _mark_expired()
            raise TokenExpired("Broker token expired")
        if r.status_code == 429:  # rate limited → back off
            time.sleep(2.0 * (attempt + 1))
            continue
        try:
            data = r.json()
        except ValueError:
            raise ProviderError(f"Unexpected broker response (HTTP {r.status_code})") from None
        if data.get("errorcode") in _EXPIRED_CODES:
            _mark_expired()
            raise TokenExpired("Broker token expired")
        if not data.get("status"):
            raise ProviderError(_scrub(f"Broker error: {data.get('message')} ({data.get('errorcode')})"))
        return data.get("data") or {}
    raise ProviderError("Broker rate limit — try again shortly")


def _parse_time(s: str | None) -> datetime:
    if s:
        for fmt in ("%d-%b-%Y %H:%M:%S", "%Y-%m-%dT%H:%M:%S%z"):
            try:
                t = datetime.strptime(s, fmt)
                return t if t.tzinfo else t.replace(tzinfo=IST)
            except ValueError:
                pass
    return now_ist()


class AngelProvider(PriceProvider):
    kind = "live"
    name = "Angel One SmartAPI"

    def available(self) -> bool:
        return is_connected()

    def quotes(self, symbols: list[str]) -> dict[str, Quote]:
        tokens = token_map(symbols)
        by_token = {v: k for k, v in tokens.items()}
        out: dict[str, Quote] = {}
        toks = list(tokens.values())
        n = _cfg()["quote_batch_size"]
        for i in range(0, len(toks), n):
            data = _post(_QUOTE, {"mode": "FULL", "exchangeTokens": {"NSE": toks[i:i + n]}},
                         "quote", _cfg()["quote_min_interval_seconds"])
            for row in data.get("fetched", []):
                sym = by_token.get(str(row.get("symbolToken")))
                if sym and row.get("ltp"):
                    out[sym] = Quote(sym, float(row["ltp"]), float(row.get("close") or 0) or None,
                                     float(row.get("tradeVolume") or 0),
                                     _parse_time(row.get("exchFeedTime")), self.kind)
        if not out:
            raise ProviderError("Broker returned no quotes")
        return out

    def history(self, symbols: list[str], start: date, end: date) -> PriceHistory:
        """Raw (unadjusted) daily candles. Max ~2000 days per call, so long ranges are chunked."""
        tokens = token_map(symbols)
        closes, vols = {}, {}
        for sym, tok in tokens.items():
            rows, s = [], start
            while s <= end:
                e = min(end, s + timedelta(days=1900))
                body = {"exchange": "NSE", "symboltoken": tok, "interval": "ONE_DAY",
                        "fromdate": f"{s:%Y-%m-%d} 09:00", "todate": f"{e:%Y-%m-%d} 15:30"}
                data = _post(_CANDLES, body, "candle", _cfg()["candle_min_interval_seconds"])
                rows += data if isinstance(data, list) else []
                s = e + timedelta(days=1)
            if rows:
                df = pd.DataFrame(rows, columns=["ts", "o", "h", "l", "c", "v"])
                idx = pd.to_datetime(df["ts"].str[:10])
                closes[sym] = pd.Series(df["c"].values, index=idx)
                vols[sym] = pd.Series(df["v"].values, index=idx)
        if not closes:
            raise ProviderError("Broker returned no candles")
        return PriceHistory(pd.DataFrame(closes).sort_index(), pd.DataFrame(vols).sort_index(),
                            adjusted=False, source=self.kind)
