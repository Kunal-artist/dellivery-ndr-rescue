"""Check a dedicated bot. Registration is explicit and never drops pending updates."""

import argparse
import os

import httpx
from dotenv import dotenv_values, load_dotenv

from app.telegram import Bot
from scripts.smoke import require


def setup(bot, name, origin, register, credentials=None):
    me = bot.request("getMe", {})
    require(
        isinstance(me, dict) and me.get("is_bot") and me.get("username"),
        "Bot identity check failed.",
    )
    print("Bot username:", me["username"])
    if not register:
        return
    require(name.lstrip("@").lower() == me["username"].lower(), "Check TELEGRAM_BOT_USERNAME.")
    target = httpx.URL(origin)
    require(
        target.scheme == "https"
        and target.host
        and target.path == "/"
        and not target.userinfo
        and not target.query
        and not target.fragment
        and target.port is None,
        "Set RESCUE_URL to the trusted HTTPS origin.",
    )
    url = str(target.join("/api/telegram/webhook"))
    info = bot.request("getWebhookInfo", {})
    require(
        isinstance(info, dict) and info.get("url") in ("", url),
        "Cannot verify webhook ownership. Use a dedicated bot with no other webhook.",
    )
    with httpx.Client(timeout=25, follow_redirects=False, trust_env=False) as client:
        status = client.post(url, json={}).status_code
        if status == 404 and credentials:
            config = dotenv_values(credentials, interpolate=False)
            require(
                config.get("OPS_TOKEN") and config.get("DATA_KEY"),
                "Missing deployment credentials.",
            )
            result = client.post(
                str(target.join("/api/ops/telegram/configure")),
                headers={"Authorization": "Bearer " + config["OPS_TOKEN"]},
                json={"sealed": bot.seal(config["DATA_KEY"], name.lstrip("@"))},
            )
            require(
                result.status_code == 204, "Could not provision the bot on the chosen deployment."
            )
            status = client.post(url, json={}).status_code
        require(status == 403, "Webhook access check failed.")
        require(
            client.post(
                url, headers={"X-Telegram-Bot-Api-Secret-Token": bot.secret}, json={}
            ).status_code
            == 204,
            "Deployment does not have matching bot credentials.",
        )
    ok = bot.request(
        "setWebhook",
        {
            "url": url,
            "secret_token": bot.secret,
            "allowed_updates": ["message"],
            "max_connections": 1,
        },
    )
    info = bot.request("getWebhookInfo", {})
    require(
        ok is True and isinstance(info, dict) and info.get("url") == url,
        "Could not confirm registration.",
    )
    print("Webhook registered. Open a new demo customer chat to test pairing.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--register", action="store_true")
    parser.add_argument(
        "--provision-from",
        metavar="FILE",
        help="Trusted deployment's private OPS_TOKEN and DATA_KEY file for first-time setup",
    )
    args = parser.parse_args()
    if args.provision_from and not args.register:
        parser.error("Choose --register to provision a bot.")
    load_dotenv(".env", interpolate=False)
    try:
        setup(
            Bot(os.getenv("TELEGRAM_BOT_TOKEN", "")),
            os.getenv("TELEGRAM_BOT_USERNAME", ""),
            os.getenv("RESCUE_URL", ""),
            args.register,
            args.provision_from,
        )
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise SystemExit("Check the bot token and the trusted deployment origin.") from None
