from __future__ import annotations

from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot.config import Settings
from bot.database.db import Database, utcnow_ts
from bot.keyboards.inline import (
    COUNTRIES,
    back_to_menu_kb,
    countries_kb,
    my_vpn_kb,
    profile_kb,
)

router = Router(name="profile")


def _days_left(expires_at: int) -> int:
    diff = expires_at - utcnow_ts()
    if diff <= 0:
        return 0
    return max(1, (diff + 86_399) // 86_400)


# --- Countries ---
@router.callback_query(F.data == "country:menu")
async def cb_country_menu(callback: CallbackQuery, db: Database) -> None:
    if not callback.from_user or not callback.message:
        return
    user = await db.get_user(callback.from_user.id)
    current = user.preferred_country if user else "NL"
    info = COUNTRIES.get(current, COUNTRIES["NL"])

    await callback.message.edit_text(
        f"<b>Выбор локации</b>\n\n"
        f"Текущая локация: <b>{info['name']} ({info['city']})</b>\n\n"
        "Все серверы работают на быстром протоколе VLESS + Reality без ограничений по трафику. Выбери страну:",
        reply_markup=countries_kb(current),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("country:set:"))
async def cb_country_set(callback: CallbackQuery, db: Database) -> None:
    if not callback.from_user or not callback.message or not callback.data:
        return
    code = callback.data.split(":")[-1].upper()
    if code not in COUNTRIES:
        await callback.answer("Локация не найдена.", show_alert=True)
        return

    await db.set_preferred_country(callback.from_user.id, code)
    info = COUNTRIES[code]
    await callback.message.edit_text(
        f"<b>Локация обновлена</b>\n\n"
        f"Выбрано: <b>{info['name']} ({info['city']})</b> · ~{info['ping']}\n\n"
        "Все локации доступны внутри твоей единой ссылки-подписки.",
        reply_markup=countries_kb(code),
    )
    await callback.answer(f"Выбрана локация: {info['name']}")


# --- Profile ---
@router.callback_query(F.data == "profile:menu")
async def cb_profile_menu(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    if not callback.from_user or not callback.message:
        return
    user = await db.get_user(callback.from_user.id)
    if not user:
        await callback.answer("Нажми /start", show_alert=True)
        return

    days = _days_left(user.expires_at) if user.is_active else 0
    sub_line = (
        f"● <b>{settings.brand_name} PLUS</b> · осталось <b>{days} дн.</b>"
        if user.is_active
        else "○ <b>Подписка не активна</b>"
    )
    handle = f"@{user.username}" if user.username else "без username"
    country = COUNTRIES.get(user.preferred_country, COUNTRIES["NL"])

    await callback.message.edit_text(
        f"<b>Профиль</b>\n\n"
        f"<b>{user.full_name or 'Пользователь'}</b> ({handle})\n"
        f"ID: <code>{user.user_id}</code>\n\n"
        f"{sub_line}\n"
        f"Локация: <b>{country['name']}</b>\n"
        f"Устройства: до <b>{settings.xui_limit_ip or '∞'}</b>\n"
        f"Баланс FRIENDS: <b>{user.balance_rub} ₽</b>\n\n"
        f"<i>{settings.brand_name} VPN · 1.0 — Интернет — твоё пространство.</i>",
        reply_markup=profile_kb(settings),
    )
    await callback.answer()


@router.callback_query(F.data == "profile:devices")
async def cb_profile_devices(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    if not callback.from_user or not callback.message:
        return
    user = await db.get_user(callback.from_user.id)
    has_active = bool(user and user.is_active)
    limit = settings.xui_limit_ip or "∞"

    await callback.message.edit_text(
        f"<b>Устройства</b>\n\n"
        f"Лимит на один аккаунт: <b>до {limit} устройств одновременно</b>.\n"
        "Ты можешь подключить iPhone, Android, Windows и macOS по одной и той же ссылке-подписке.\n\n"
        "Если нужно подключить новое устройство — просто открой «Настроить VPN» и отсканируй QR-код.",
        reply_markup=my_vpn_kb(has_active=has_active),
    )
    await callback.answer()


@router.callback_query(F.data == "profile:payments")
async def cb_profile_payments(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    if not callback.from_user or not callback.message:
        return
    payments = await db.get_user_payments(callback.from_user.id, limit=10)
    if not payments:
        text = "<b>История оплат</b>\n\nУ тебя пока нет оплаченных подписок."
    else:
        lines = ["<b>История оплат</b>\n"]
        for p in payments:
            ts = p.get("paid_at") or p["created_at"]
            dt_str = datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%d.%m.%Y")
            plan = settings.plans.get(p["plan_code"])
            plan_title = plan.title if plan else p["plan_code"]
            lines.append(f"• {dt_str} — <b>SVOBODA PLUS ({plan_title})</b> · {p['amount_rub']} ₽")
        text = "\n".join(lines)

    await callback.message.edit_text(text, reply_markup=back_to_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "profile:gift")
async def cb_profile_gift(callback: CallbackQuery, settings: Settings) -> None:
    if not callback.message:
        return
    await callback.message.edit_text(
        f"<b>{settings.brand_name} GIFT</b>\n\n"
        "Хочешь подарить подписку другу или близкому?\n"
        f"Напиши в поддержку <b>{settings.support_username}</b> — мы оформим подарочный промокод на 1, 3, 6 или 12 месяцев.",
        reply_markup=back_to_menu_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "profile:about")
async def cb_profile_about(callback: CallbackQuery, settings: Settings) -> None:
    if not callback.message:
        return
    await callback.message.edit_text(
        f"<b>{settings.brand_name} VPN · 1.0</b>\n"
        "<i>Интернет — твоё пространство.</i>\n\n"
        "• Современный протокол VLESS + Reality\n"
        f"• До {settings.xui_limit_ip or '∞'} устройств на один аккаунт\n"
        f"• {settings.trial_days} дней бесплатно на старт\n"
        f"• Программа SVOBODA FRIENDS: +{settings.referral_bonus_days} дней и {settings.referral_percent}% с покупок\n\n"
        f"Поддержка: {settings.support_username}",
        reply_markup=back_to_menu_kb(),
    )
    await callback.answer()
