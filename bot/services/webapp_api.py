from __future__ import annotations

import hashlib
import hmac
import json
import logging
from pathlib import Path
from urllib.parse import parse_qsl

from aiohttp import web

from bot.config import Settings
from bot.database.db import Database, utcnow_ts
from bot.keyboards.inline import COUNTRIES
from bot.services.subscription import SubscriptionService

logger = logging.getLogger(__name__)

MINIAPP_FILE = Path(__file__).resolve().parents[2] / "docs" / "index.html"


def verify_telegram_init_data(init_data: str, bot_token: str) -> dict | None:
    """Validate Telegram Mini App initData signature using HMAC-SHA256."""
    if not init_data or not bot_token:
        return None
    try:
        pairs = dict(parse_qsl(init_data, keep_blank_values=True))
        received_hash = pairs.pop("hash", None)
        if not received_hash:
            return None
        data_check_string = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
        secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(expected_hash, received_hash):
            return None
        user_raw = pairs.get("user")
        return json.loads(user_raw) if user_raw else None
    except Exception:
        return None


def _days_left(expires_at: int) -> int:
    diff = expires_at - utcnow_ts()
    if diff <= 0:
        return 0
    return max(1, (diff + 86_399) // 86_400)


async def start_webapp_server(
    port: int,
    db: Database,
    sub_service: SubscriptionService,
    settings: Settings,
) -> web.AppRunner:
    app = web.Application()

    def _auth_user(request: web.Request) -> dict | None:
        init_data = request.headers.get("X-Telegram-Init-Data", "")
        return verify_telegram_init_data(init_data, settings.bot_token)

    async def handle_health(_request: web.Request) -> web.Response:
        return web.Response(text="OK")

    async def handle_index(_request: web.Request) -> web.StreamResponse:
        if MINIAPP_FILE.exists():
            return web.FileResponse(MINIAPP_FILE)
        return web.Response(text="SVOBODA VPN API is running")

    async def handle_me(request: web.Request) -> web.Response:
        tg_user = _auth_user(request)
        if not tg_user:
            return web.json_response({"error": "unauthorized"}, status=401)
        uid = int(tg_user["id"])
        full_name = " ".join(filter(None, [tg_user.get("first_name"), tg_user.get("last_name")]))
        user, _ = await db.upsert_user(uid, tg_user.get("username"), full_name)
        stats = await db.get_referral_stats(uid)
        payments = await db.get_user_payments(uid, limit=10)
        ref_events = await db.get_user_referral_events(uid, limit=10)

        return web.json_response(
            {
                "user": {
                    "id": user.user_id,
                    "username": user.username,
                    "full_name": user.full_name,
                    "is_active": user.is_active,
                    "trial_used": user.trial_used,
                    "days_left": _days_left(user.expires_at) if user.is_active else 0,
                    "expires_at": user.expires_at,
                    "vpn_sub_url": user.vpn_sub_url or "",
                    "preferred_country": user.preferred_country,
                    "balance_rub": user.balance_rub,
                },
                "stats": stats,
                "payments": payments,
                "referral_events": ref_events,
            }
        )

    async def handle_trial(request: web.Request) -> web.Response:
        tg_user = _auth_user(request)
        if not tg_user:
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            res = await sub_service.activate_trial(int(tg_user["id"]))
        except PermissionError:
            return web.json_response({"error": "Пробный период уже использован"}, status=400)
        return web.json_response(
            {
                "ok": True,
                "days_added": res.days_added,
                "vpn_sub_url": res.user.vpn_sub_url,
                "days_left": _days_left(res.user.expires_at),
            }
        )

    async def handle_country(request: web.Request) -> web.Response:
        tg_user = _auth_user(request)
        if not tg_user:
            return web.json_response({"error": "unauthorized"}, status=401)
        body = await request.json()
        code = str(body.get("code", "")).upper()
        if code not in COUNTRIES:
            return web.json_response({"error": "Локация не найдена"}, status=400)
        await db.set_preferred_country(int(tg_user["id"]), code)
        return web.json_response({"ok": True, "code": code})

    async def handle_promo(request: web.Request) -> web.Response:
        tg_user = _auth_user(request)
        if not tg_user:
            return web.json_response({"error": "unauthorized"}, status=401)
        body = await request.json()
        code = str(body.get("code", "")).strip()
        try:
            bonus_days = await db.redeem_promo_code(code, int(tg_user["id"]))
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        updated = await sub_service.grant_days(int(tg_user["id"]), bonus_days)
        return web.json_response(
            {"ok": True, "bonus_days": bonus_days, "days_left": _days_left(updated.expires_at)}
        )

    async def handle_withdraw(request: web.Request) -> web.Response:
        tg_user = _auth_user(request)
        if not tg_user:
            return web.json_response({"error": "unauthorized"}, status=401)
        body = await request.json()
        amount = int(body.get("amount", 0))
        details = str(body.get("details", "")).strip()
        if not details:
            return web.json_response({"error": "Укажи реквизиты"}, status=400)
        try:
            req_id = await db.create_withdrawal(int(tg_user["id"]), amount, details)
        except ValueError as exc:
            return web.json_response({"error": str(exc)}, status=400)
        return web.json_response({"ok": True, "request_id": req_id})

    app.router.add_get("/", handle_index)
    app.router.add_get("/health", handle_health)
    app.router.add_get("/api/me", handle_me)
    app.router.add_post("/api/trial", handle_trial)
    app.router.add_post("/api/country", handle_country)
    app.router.add_post("/api/promo", handle_promo)
    app.router.add_post("/api/withdraw", handle_withdraw)

    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    logger.info("SVOBODA WebApp + API server listening on 0.0.0.0:%s", port)
    return runner
