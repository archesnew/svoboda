from __future__ import annotations

import secrets

from aiogram import F, Router
from aiogram.types import CallbackQuery, LabeledPrice, Message, PreCheckoutQuery

from bot.config import Settings
from bot.database.db import Database
from bot.handlers.subscription import notify_referrer
from bot.keyboards.inline import (
    back_to_menu_kb,
    external_invoice_kb,
    my_vpn_kb,
    payment_methods_kb,
    plans_kb,
)
from bot.services.payments import CryptoBotClient, FileStoragerPayClient
from bot.services.subscription import SubscriptionService

router = Router(name="payments")


def _plans_text(settings: Settings, tier: str) -> str:
    if tier == "team":
        return (
            f"<b>{settings.brand_name} TEAM</b>\n"
            "<i>Корпоративный доступ для команд, студий и бизнеса.</i>\n\n"
            "• <b>Start (до 10 чел.)</b> — <b>1 990 ₽ / мес</b>\n"
            "• <b>Pro (до 25 чел.)</b> — <b>3 990 ₽ / мес</b>\n"
            "• <b>Custom (25+ чел.)</b> — индивидуальные условия\n\n"
            "Что входит:\n"
            "• Выделенный приватный сервер только под вашу команду\n"
            "• Личный ключ каждому сотруднику и отзыв доступа в 1 клик\n"
            "• Приоритетная поддержка SVOBODA CARE"
        )
    if tier == "family":
        return (
            f"<b>{settings.brand_name} FAMILY</b>\n"
            "<i>Для семьи и компании друзей — до 5 человек.</i>\n\n"
            f"• До <b>5 участников</b> (свой личный ключ у каждого) и до <b>{settings.family_limit_ip} устройств</b>\n"
            "• Приглашение по одной ссылке в Telegram\n"
            "• Оставшиеся дни сохранятся при продлении\n\n"
            "Выбери удобный срок подписки:"
        )
    return (
        f"<b>{settings.brand_name} PLUS</b>\n"
        "<i>Оставайся на связи.</i>\n\n"
        f"• До <b>{settings.xui_limit_ip or 3} устройств</b> одновременно\n"
        "• Все доступные страны без ограничений по трафику\n"
        "• Оставшиеся дни сохранятся при продлении\n\n"
        "Выбери удобный срок подписки:"
    )


@router.callback_query(F.data == "plans:list")
async def cb_plans(callback: CallbackQuery, settings: Settings) -> None:
    if not callback.message:
        return
    await callback.message.edit_text(
        _plans_text(settings, "plus"),
        reply_markup=plans_kb(settings, tier="plus"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("plans:tier:"))
async def cb_plans_tier(callback: CallbackQuery, settings: Settings) -> None:
    if not callback.message or not callback.data:
        return
    tier = callback.data.split(":")[-1]
    if tier not in ("plus", "family", "team"):
        tier = "plus"
    await callback.message.edit_text(
        _plans_text(settings, tier),
        reply_markup=plans_kb(settings, tier=tier),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("plan:select:"))
async def cb_plan_select(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message or not callback.data:
        return
    plan_code = callback.data.split(":")[-1]
    plan = settings.plans.get(plan_code)
    if not plan:
        await callback.answer("Тариф не найден.", show_alert=True)
        return

    user = await db.get_user(callback.from_user.id)
    if not user:
        await callback.answer("Нажмите /start", show_alert=True)
        return

    await callback.message.edit_text(
        f"📦 <b>Тариф: {plan.title}</b> ({plan.days} дн.)\n"
        f"💵 Стоимость: <b>{plan.price_rub} ₽</b> или <b>{plan.price_stars} ⭐</b>\n\n"
        "Выберите удобный способ оплаты:",
        reply_markup=payment_methods_kb(plan, user, settings),
    )
    await callback.answer()


# --- Pay from referral balance ---
@router.callback_query(F.data.startswith("pay:balance:"))
async def cb_pay_balance(
    callback: CallbackQuery,
    db: Database,
    sub_service: SubscriptionService,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message or not callback.data:
        return
    plan_code = callback.data.split(":")[-1]
    plan = settings.plans.get(plan_code)
    if not plan:
        await callback.answer("Тариф не найден.", show_alert=True)
        return

    try:
        result = await sub_service.buy_with_referral_balance(callback.from_user.id, plan)
    except ValueError:
        await callback.answer("Недостаточно средств на реферальном балансе.", show_alert=True)
        return

    await db.create_payment(
        user_id=callback.from_user.id,
        provider="referral_balance",
        external_id=f"bal_{callback.from_user.id}_{secrets.token_hex(6)}",
        plan_code=plan.code,
        amount_rub=plan.price_rub,
        status="paid",
    )
    await notify_referrer(callback.bot, result.referrer_notice)

    expires_str = result.user.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if result.user.expires_dt else "—"
    await callback.message.edit_text(
        f"✅ <b>Оплачено с реферального баланса!</b>\n\n"
        f"Подписка продлена на <b>{plan.days} дн.</b> (до <code>{expires_str}</code>).\n\n"
        f"🔗 <b>Ссылка-подписка:</b>\n<code>{result.user.vpn_sub_url}</code>",
        reply_markup=my_vpn_kb(has_active=True),
    )
    await callback.answer("Готово!")


# --- Telegram Stars ---
@router.callback_query(F.data.startswith("pay:stars:"))
async def cb_pay_stars(callback: CallbackQuery, settings: Settings) -> None:
    if not callback.message or not callback.data:
        return
    plan_code = callback.data.split(":")[-1]
    plan = settings.plans.get(plan_code)
    if not plan:
        await callback.answer("Тариф не найден.", show_alert=True)
        return

    await callback.message.answer_invoice(
        title=f"{settings.brand_name} — {plan.title}",
        description=f"Подписка на {plan.days} дней (VLESS + Reality)",
        payload=f"stars:{plan.code}",
        provider_token="",  # Empty string is required for Telegram Stars (XTR)
        currency="XTR",
        prices=[LabeledPrice(label=plan.title, amount=plan.price_stars)],
    )
    await callback.answer()


@router.pre_checkout_query()
async def on_pre_checkout(query: PreCheckoutQuery) -> None:
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_successful_stars_payment(
    message: Message,
    db: Database,
    sub_service: SubscriptionService,
    settings: Settings,
) -> None:
    if not message.from_user or not message.successful_payment:
        return

    payload = message.successful_payment.invoice_payload
    if not payload.startswith("stars:"):
        return

    plan_code = payload.split(":", 1)[1]
    plan = settings.plans.get(plan_code)
    if not plan:
        return

    charge_id = message.successful_payment.telegram_payment_charge_id
    await db.create_payment(
        user_id=message.from_user.id,
        provider="telegram_stars",
        external_id=charge_id,
        plan_code=plan.code,
        amount_rub=plan.price_rub,
        status="paid",
    )
    result = await sub_service.apply_paid_plan(
        user_id=message.from_user.id,
        plan=plan,
        amount_rub=plan.price_rub,
    )
    await notify_referrer(message.bot, result.referrer_notice)

    expires_str = result.user.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if result.user.expires_dt else "—"
    await message.answer(
        f"✅ <b>Оплата через Telegram Stars прошла!</b>\n\n"
        f"Подписка активна до: <code>{expires_str}</code>\n\n"
        f"🔗 <b>Ссылка-подписка:</b>\n<code>{result.user.vpn_sub_url}</code>",
        reply_markup=my_vpn_kb(has_active=True),
    )


# --- CryptoBot ---
@router.callback_query(F.data.startswith("pay:cryptobot:"))
async def cb_pay_cryptobot(
    callback: CallbackQuery,
    db: Database,
    cryptobot: CryptoBotClient | None,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message or not callback.data:
        return
    if cryptobot is None:
        await callback.answer(
            "CryptoBot ещё не подключён. Добавьте CRYPTOBOT_TOKEN в .env.",
            show_alert=True,
        )
        return

    plan_code = callback.data.split(":")[-1]
    plan = settings.plans.get(plan_code)
    if not plan:
        await callback.answer("Тариф не найден.", show_alert=True)
        return

    try:
        invoice = await cryptobot.create_invoice(
            amount_rub=plan.price_rub,
            description=f"{settings.brand_name} — {plan.title}",
            payload=f"{callback.from_user.id}:{plan.code}",
        )
    except Exception as exc:
        await callback.answer(f"Ошибка CryptoBot: {exc}", show_alert=True)
        return

    await db.create_payment(
        user_id=callback.from_user.id,
        provider="cryptobot",
        external_id=invoice.external_id,
        plan_code=plan.code,
        amount_rub=plan.price_rub,
        status="pending",
    )
    await callback.message.edit_text(
        f"🪙 <b>Счёт CryptoBot создан</b>\n\n"
        f"Тариф: <b>{plan.title}</b>\n"
        f"Сумма: <b>{plan.price_rub} ₽</b> (USDT / TON / BTC)\n\n"
        "1. Нажмите «Перейти к оплате».\n"
        "2. После оплаты вернитесь и нажмите «Я оплатил — проверить».",
        reply_markup=external_invoice_kb(invoice.pay_url, "cryptobot", invoice.external_id),
    )
    await callback.answer()


# --- pay.file-storager.ru ---
@router.callback_query(F.data.startswith("pay:filestorager:"))
async def cb_pay_filestorager(
    callback: CallbackQuery,
    db: Database,
    filestorager: FileStoragerPayClient | None,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message or not callback.data:
        return
    if filestorager is None:
        await callback.answer(
            "Шлюз pay.file-storager.ru ещё не настроен. Заполните FILESTORAGER_SHOP_ID и FILESTORAGER_API_KEY в .env.",
            show_alert=True,
        )
        return

    plan_code = callback.data.split(":")[-1]
    plan = settings.plans.get(plan_code)
    if not plan:
        await callback.answer("Тариф не найден.", show_alert=True)
        return

    order_id = f"fs_{callback.from_user.id}_{secrets.token_hex(6)}"
    try:
        invoice = await filestorager.create_invoice(
            order_id=order_id,
            amount_rub=plan.price_rub,
            description=f"{settings.brand_name} — {plan.title}",
        )
    except Exception as exc:
        await callback.answer(f"Ошибка шлюза оплаты: {exc}", show_alert=True)
        return

    await db.create_payment(
        user_id=callback.from_user.id,
        provider="filestorager",
        external_id=invoice.external_id,
        plan_code=plan.code,
        amount_rub=plan.price_rub,
        status="pending",
    )
    await callback.message.edit_text(
        f"💳 <b>Счёт на оплату создан (Карта РФ / СБП)</b>\n\n"
        f"Тариф: <b>{plan.title}</b>\n"
        f"Сумма: <b>{plan.price_rub} ₽</b>\n\n"
        "1. Нажмите «Перейти к оплате».\n"
        "2. После оплаты вернитесь сюда и нажмите «Я оплатил — проверить».",
        reply_markup=external_invoice_kb(invoice.pay_url, "filestorager", invoice.external_id),
    )
    await callback.answer()


# --- Check external payment status ---
@router.callback_query(F.data.startswith("pay:check:"))
async def cb_check_payment(
    callback: CallbackQuery,
    db: Database,
    sub_service: SubscriptionService,
    cryptobot: CryptoBotClient | None,
    filestorager: FileStoragerPayClient | None,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message or not callback.data:
        return
    parts = callback.data.split(":", 3)
    if len(parts) != 4:
        await callback.answer("Неверный формат платежа.", show_alert=True)
        return

    _, _, provider, external_id = parts
    payment = await db.get_payment_by_external_id(external_id)
    if not payment:
        await callback.answer("Платёж не найден.", show_alert=True)
        return
    if payment["status"] == "paid":
        await callback.answer("Этот платёж уже был зачислен!", show_alert=True)
        return

    is_paid = False
    if provider == "cryptobot" and cryptobot is not None:
        is_paid = await cryptobot.is_invoice_paid(external_id)
    elif provider == "filestorager" and filestorager is not None:
        is_paid = await filestorager.is_invoice_paid(external_id)

    if not is_paid:
        await callback.answer("Оплата ещё не поступила. Попробуйте через 10–15 секунд.", show_alert=True)
        return

    marked = await db.mark_payment_paid(external_id)
    if not marked:
        await callback.answer("Платёж уже обработан.", show_alert=True)
        return

    plan = settings.plans.get(payment["plan_code"])
    if not plan:
        await callback.answer("Тариф не найден.", show_alert=True)
        return

    result = await sub_service.apply_paid_plan(
        user_id=payment["user_id"],
        plan=plan,
        amount_rub=payment["amount_rub"],
    )
    await notify_referrer(callback.bot, result.referrer_notice)

    expires_str = result.user.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if result.user.expires_dt else "—"
    await callback.message.edit_text(
        f"✅ <b>Оплата подтверждена!</b>\n\n"
        f"Подписка продлена до: <code>{expires_str}</code>\n\n"
        f"🔗 <b>Ссылка-подписка:</b>\n<code>{result.user.vpn_sub_url}</code>",
        reply_markup=my_vpn_kb(has_active=True),
    )
    await callback.answer("Подписка активирована!")
