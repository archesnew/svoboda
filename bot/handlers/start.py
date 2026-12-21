from __future__ import annotations

from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.database.db import Database, UserRecord
from bot.keyboards.inline import COUNTRIES, main_menu_kb

router = Router(name="start")


def format_home_text(user: UserRecord, settings: Settings) -> str:
    demo_badge = "\n<i>Демо-режим (без подключённого VPS)</i>" if settings.vpn_demo_mode else ""

    if user.is_active and user.expires_dt:
        expires_str = user.expires_dt.strftime("%d.%m.%Y %H:%M UTC")
        status_line = f"● <b>Доступ активен</b> до <code>{expires_str}</code>"
    else:
        status_line = "○ <b>Подписка не активна</b>"

    country = COUNTRIES.get(user.preferred_country, COUNTRIES["NL"])
    return (
        f"<b>{settings.brand_name}</b>{demo_badge}\n"
        f"<i>Интернет — твоё пространство.</i>\n\n"
        f"{status_line}\n"
        f"Локация: <b>{country['name']} ({country['city']})</b>\n"
        f"Баланс FRIENDS: <b>{user.balance_rub} ₽</b>\n\n"
        f"Выбери действие ниже:"
    )


def _parse_referrer_id(args: str | None) -> int | None:
    if not args:
        return None
    raw = args.strip()
    if raw.startswith("ref_"):
        raw = raw[4:]
    return int(raw) if raw.isdigit() else None


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    db: Database,
    settings: Settings,
) -> None:
    if not message.from_user:
        return
    await state.clear()

    referrer_id = _parse_referrer_id(command.args)
    user, is_new = await db.upsert_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
        referrer_id=referrer_id,
    )

    if is_new and user.referrer_id:
        try:
            await message.bot.send_message(
                user.referrer_id,
                f"По твоей ссылке зашёл новый друг.\n"
                f"Как только он активирует триал или тариф, ты получишь "
                f"<b>+{settings.referral_bonus_days} дней</b> и <b>{settings.referral_percent}%</b> с его покупок.",
            )
        except Exception:
            pass

    await message.answer(
        format_home_text(user, settings),
        reply_markup=main_menu_kb(user, settings),
    )


@router.callback_query(F.data == "menu:home")
async def cb_home(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message:
        return
    await state.clear()
    user, _ = await db.upsert_user(
        user_id=callback.from_user.id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name,
    )
    text = format_home_text(user, settings)
    markup = main_menu_kb(user, settings)
    if callback.message.photo:
        await callback.message.answer(text, reply_markup=markup)
    else:
        await callback.message.edit_text(text, reply_markup=markup)
    await callback.answer()
