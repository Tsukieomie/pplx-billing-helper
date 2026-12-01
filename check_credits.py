#!/usr/bin/env python3
"""Print your Perplexity Computer credit balance from the terminal.

Uses the same read-only endpoint CodexBar and friends use:
    GET https://www.perplexity.ai/rest/billing/credits?version=2.18&source=default
authenticated with your existing browser session cookie. Nothing is written.

Cookie resolution order:
  1. $PERPLEXITY_COOKIE        full "Cookie:" header value
  2. $PERPLEXITY_SESSION_TOKEN bare session-token value
  3. Chrome cookies for perplexity.ai via rookiepy (macOS), then browser-cookie3
     (Chrome / Safari / Firefox / Brave / Edge) as a fallback

Exit code 0 = ok, 2 = not logged in, 3 = low balance, 1 = other error.
The cookie is never printed or returned; only balances leave this module.
"""
from __future__ import annotations

import json
import os
import sys
import time

import requests

URL = "https://www.perplexity.ai/rest/billing/credits?version=2.18&source=default"
SESSION_COOKIE_NAMES = (
    "__Secure-authjs.session-token",
    "authjs.session-token",
    "__Secure-next-auth.session-token",
    "next-auth.session-token",
)


class NotLoggedIn(RuntimeError):
    """No usable perplexity.ai session (missing or rejected cookie)."""


def _keep(name: str) -> bool:
    return name in SESSION_COOKIE_NAMES or name.startswith("__Secure")


def _cookie_from_rookiepy() -> str | None:
    try:
        import rookiepy  # type: ignore
    except ImportError:
        return None
    for loader in (rookiepy.chrome, rookiepy.brave, rookiepy.edge, rookiepy.firefox, rookiepy.safari):
        try:
            cookies = loader(["perplexity.ai"])
        except Exception:
            continue
        pairs = [f"{c['name']}={c['value']}" for c in cookies if _keep(c["name"])]
        if pairs:
            return "; ".join(pairs)
    return None


def _cookie_from_browser_cookie3() -> str | None:
    try:
        import browser_cookie3  # type: ignore
    except ImportError:
        return None
    for loader in (browser_cookie3.chrome, browser_cookie3.safari, browser_cookie3.firefox,
                   browser_cookie3.brave, browser_cookie3.edge):
        try:
            jar = loader(domain_name="perplexity.ai")
        except Exception:
            continue
        pairs = [f"{c.name}={c.value}" for c in jar if _keep(c.name)]
        if pairs:
            return "; ".join(pairs)
    return None


def resolve_cookie() -> str | None:
    if os.getenv("PERPLEXITY_COOKIE"):
        return os.environ["PERPLEXITY_COOKIE"]
    if os.getenv("PERPLEXITY_SESSION_TOKEN"):
        return f"{SESSION_COOKIE_NAMES[0]}={os.environ['PERPLEXITY_SESSION_TOKEN']}"
    return _cookie_from_rookiepy() or _cookie_from_browser_cookie3()


def cents(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def fetch_raw() -> dict:
    cookie = resolve_cookie()
    if not cookie:
        raise NotLoggedIn("No Perplexity session cookie found. Sign in at perplexity.ai in Chrome "
                          "(and allow Keychain access to Chrome Safe Storage), or set PERPLEXITY_COOKIE.")
    r = requests.get(URL, headers={
        "Cookie": cookie,
        "Origin": "https://www.perplexity.ai",
        "Referer": "https://www.perplexity.ai/account/usage",
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/128 Safari/537.36",
    }, timeout=20)
    if r.status_code in (401, 403):
        raise NotLoggedIn("Session cookie rejected - log out/in to perplexity.ai in Chrome and retry.")
    r.raise_for_status()
    return r.json()


def summarize(data: dict) -> dict:
    """Reduce the raw billing payload to balances only (no identifiers, no cookie)."""
    grants = data.get("credit_grants") or data.get("creditGrants") or []
    now = time.time()
    recurring = sum(cents(g.get("amount_cents")) for g in grants if g.get("type") == "recurring")
    promo = sum(cents(g.get("amount_cents")) for g in grants
                if g.get("type") == "promotional" and cents(g.get("expires_at_ts") or float("inf")) > now)
    purchased = max(sum(cents(g.get("amount_cents")) for g in grants if g.get("type") == "purchased"),
                    cents(data.get("current_period_purchased_cents")))
    used = cents(data.get("total_usage_cents"))

    # Perplexity consumes recurring -> purchased -> bonus
    rec_used = min(used, recurring); used -= rec_used
    pur_used = min(used, purchased); used -= pur_used
    promo_used = min(used, promo)

    renewal = data.get("renewal_date_ts")
    total_left = (recurring - rec_used) + (purchased - pur_used) + (promo - promo_used)
    threshold = float(os.getenv("PPLX_LOW_CREDITS", "500"))
    return {
        "recurring_left": recurring - rec_used, "recurring_total": recurring,
        "purchased_left": purchased - pur_used, "purchased_total": purchased,
        "bonus_left": promo - promo_used, "bonus_total": promo,
        "total_left": total_left,
        "renews": time.strftime("%Y-%m-%d", time.localtime(renewal)) if renewal else None,
        "low": total_left < threshold, "low_threshold": threshold,
    }


def get_credits() -> dict:
    """Library entry point (used by mcp_server.py)."""
    return summarize(fetch_raw())


def main() -> int:
    try:
        data = fetch_raw()
    except NotLoggedIn as e:
        print(e, file=sys.stderr)
        return 2
    if "--json" in sys.argv:
        print(json.dumps(data, indent=2))
        return 0
    c = summarize(data)
    print(f"Recurring : {c['recurring_left']:>8.0f} / {c['recurring_total']:.0f}   (renews {c['renews'] or 'n/a'})")
    print(f"Purchased : {c['purchased_left']:>8.0f} / {c['purchased_total']:.0f}")
    print(f"Bonus     : {c['bonus_left']:>8.0f} / {c['bonus_total']:.0f}")
    print(f"TOTAL LEFT: {c['total_left']:>8.0f} credits")
    if c["low"]:
        print(f"\nLOW: below {c['low_threshold']:.0f}. Run:  python pplx_billing.py buy", file=sys.stderr)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
