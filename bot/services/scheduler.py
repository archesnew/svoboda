from __future__ import annotations

import asyncio
import logging

from aiogram import Bot

from bot.config import Settings
from bot.database.db import Database
from bot.handlers.subscription import notify_referrer
from bot.keyboards.inline import expiry_reminder_kb, my_vpn_kb
from bot.services.payments import CryptoBotClient, FileStoragerPayClient
from bot.services.subscription import SubscriptionService

logger = logging.getLogger(__name__)


async def run_expiry_reminders_once(
    bot: Bot,
    db: Database,
    settings: Settings,
) -> int:
    reminders = await db.get_expiry_reminders()
    sent = 0
    for user, kind in reminders:
        expires_str = user.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if user.expires_dt else "—"
        if kind == "3d":
            text = (
                f"⏳ <b>Подписка {settings.brand_name} заканчивается через 3 дня</b>\n\n"
                f"Дата окончания: <code>{expires_str}</code>\n"
                "Продлите заранее, чтобы VPN не отключился в неподходящий момент."
            )
        elif kind == "1d":
            text = (
                f"⚠️ <b>Осталось меньше суток до окончания {settings.brand_name}</b>\n\n"
                f"Дата окончания: <code>{expires_str}</code>\n"
                "Нажмите кнопку ниже, чтобы продлить доступ."
            )
        else:
            text = (
                f"🔴 <b>Подписка {settings.brand_name} истекла</b>\n\n"
                "Доступ к VPN приостановлен. Выберите тариф, чтобы сразу восстановить подключение."
            )

        try:
            await bot.send_message(user.user_id, text, reply_markup=expiry_reminder_kb())
            sent += 1
        except Exception as exc:
            logger.debug("Failed to send %s reminder to %s: %s", kind, user.user_id, exc)
        finally:
            await db.mark_expiry_notified(user.user_id, kind, user.expires_at)

    return sent


async def run_pending_payments_once(
    bot: Bot,
    db: Database,
    sub_service: SubscriptionService,
    cryptobot: CryptoBotClient | None,
    filestorager: FileStoragerPayClient | None,
    settings: Settings,
) -> int:
    if cryptobot is None and filestorager is None:
        return 0

    pending = await db.get_pending_payments()
    processed = 0

    for payment in pending:
        provider = payment["provider"]
        external_id = payment["external_id"]
        is_paid = False

        try:
            if provider == "cryptobot" and cryptobot is not None:
                is_paid = await cryptobot.is_invoice_paid(external_id)
            elif provider == "filestorager" and filestorager is not None:
                is_paid = await filestorager.is_invoice_paid(external_id)
        except Exception as exc:
            logger.warning("Auto-check failed for %s/%s: %s", provider, external_id, exc)
            continue

        if not is_paid:
            continue

        marked = await db.mark_payment_paid(external_id)
        if not marked:
            continue

        plan = settings.plans.get(payment["plan_code"])
        if not plan:
            continue

        try:
            result = await sub_service.apply_paid_plan(
                user_id=payment["user_id"],
                plan=plan,
                amount_rub=payment["amount_rub"],
            )
            await notify_referrer(bot, result.referrer_notice)
            expires_str = (
                result.user.expires_dt.strftime("%d.%m.%Y %H:%M UTC")
                if result.user.expires_dt
                else "—"
            )
            await bot.send_message(
                payment["user_id"],
                f"✅ <b>Оплата подтверждена автоматически!</b>\n\n"
                f"Подписка продлена до: <code>{expires_str}</code>\n\n"
                f"🔗 <b>Ссылка-подписка:</b>\n<code>{result.user.vpn_sub_url}</code>",
                reply_markup=my_vpn_kb(has_active=True),
            )
            processed += 1
        except Exception as exc:
            logger.exception("Failed to fulfill auto-checked payment %s: %s", external_id, exc)

    return processed


async def expiry_reminder_loop(
    bot: Bot,
    db: Database,
    settings: Settings,
    interval_seconds: int = 900,
) -> None:
    while True:
        try:
            await run_expiry_reminders_once(bot, db, settings)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Error in expiry_reminder_loop: %s", exc)
        await asyncio.sleep(interval_seconds)


async def pending_payments_loop(
    bot: Bot,
    db: Database,
    sub_service: SubscriptionService,
    cryptobot: CryptoBotClient | None,
    filestorager: FileStoragerPayClient | None,
    settings: Settings,
    interval_seconds: int = 20,
) -> None:
    while True:
        try:
            await run_pending_payments_once(
                bot=bot,
                db=db,
                sub_service=sub_service,
                cryptobot=cryptobot,
                filestorager=filestorager,
                settings=settings,
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("Error in pending_payments_loop: %s", exc)
        await asyncio.sleep(interval_seconds)
