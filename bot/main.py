from __future__ import annotations

import asyncio
import logging
import os

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.types import MenuButtonWebApp, WebAppInfo

from bot.config import load_settings
from bot.database.db import Database
from bot.handlers import admin, family, payments, profile, promo, referral, start, subscription
from bot.services.payments import CryptoBotClient, FileStoragerPayClient
from bot.services.scheduler import expiry_reminder_loop, pending_payments_loop
from bot.services.subscription import SubscriptionService
from bot.services.vpn_panel import create_vpn_panel
from bot.services.webapp_api import start_webapp_server


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    )
    settings = load_settings()
    if not settings.bot_token or "PUT_YOUR_BOT_TOKEN_HERE" in settings.bot_token:
        raise RuntimeError(
            "BOT_TOKEN не задан! Скопируйте .env.example в .env и вставьте токен от @BotFather."
        )

    db = Database(settings.db_path)
    await db.connect()

    panel = create_vpn_panel(settings)
    sub_service = SubscriptionService(db=db, panel=panel, settings=settings)

    cryptobot = CryptoBotClient(settings) if settings.cryptobot_enabled else None
    filestorager = FileStoragerPayClient(settings) if settings.filestorager_enabled else None

    session = AiohttpSession(proxy=settings.bot_proxy) if settings.bot_proxy.strip() else None
    bot = Bot(
        token=settings.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher()
    dp.include_router(admin.router)
    dp.include_router(start.router)
    dp.include_router(promo.router)
    dp.include_router(family.router)
    dp.include_router(profile.router)
    dp.include_router(subscription.router)
    dp.include_router(payments.router)
    dp.include_router(referral.router)

    health_runner: web.AppRunner | None = None
    port_raw = os.getenv("PORT", "").strip()
    if port_raw.isdigit():
        health_runner = await start_webapp_server(
            port=int(port_raw),
            db=db,
            sub_service=sub_service,
            settings=settings,
        )

    if settings.webapp_url.strip():
        try:
            await bot.set_chat_menu_button(
                menu_button=MenuButtonWebApp(
                    text="SVOBODA",
                    web_app=WebAppInfo(url=settings.webapp_url.strip()),
                )
            )
        except Exception as exc:
            logging.warning("Failed to set chat menu button: %s", exc)

    logging.info(
        "Starting %s bot (demo_mode=%s)...",
        settings.brand_name,
        settings.vpn_demo_mode,
    )
    bg_tasks = [
        asyncio.create_task(expiry_reminder_loop(bot=bot, db=db, settings=settings)),
        asyncio.create_task(
            pending_payments_loop(
                bot=bot,
                db=db,
                sub_service=sub_service,
                cryptobot=cryptobot,
                filestorager=filestorager,
                settings=settings,
            )
        ),
    ]
    try:
        await dp.start_polling(
            bot,
            db=db,
            settings=settings,
            sub_service=sub_service,
            cryptobot=cryptobot,
            filestorager=filestorager,
        )
    finally:
        for task in bg_tasks:
            task.cancel()
        await asyncio.gather(*bg_tasks, return_exceptions=True)
        if health_runner is not None:
            await health_runner.cleanup()
        await bot.session.close()
        await panel.close()
        if cryptobot:
            await cryptobot.close()
        if filestorager:
            await filestorager.close()
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
