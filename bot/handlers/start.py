from __future__ import annotations

from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.database.db import Database, UserRecord
from bot.keyboards.inline import COUNTRIES, main_menu_kb, my_vpn_kb
from bot.services.subscription import SubscriptionService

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


def _parse_start_arg(args: str | None) -> tuple[int | None, str | None]:
    if not args:
        return None, None
    raw = args.strip()
    if raw.startswith("fam_"):
        return None, raw[4:].strip() or None
    if raw.startswith("ref_"):
        raw = raw[4:]
    return (int(raw) if raw.isdigit() else None), None


@router.message(CommandStart())
async def cmd_start(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    db: Database,
    sub_service: SubscriptionService,
    settings: Settings,
) -> None:
    if not message.from_user:
        return
    await state.clear()

    referrer_id, family_token = _parse_start_arg(command.args)
    user, is_new = await db.upsert_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name,
        referrer_id=referrer_id,
    )

    if family_token:
        try:
            updated_member, owner = await sub_service.join_family_by_token(
                member_id=message.from_user.id,
                token=family_token,
            )
            expires_str = (
                updated_member.expires_dt.strftime("%d.%m.%Y %H:%M UTC")
                if updated_member.expires_dt
                else "—"
            )
            await message.answer(
                f"<b>Добро пожаловать в {settings.brand_name} FAMILY!</b>\n\n"
                f"Ты подключён к семейной группе. Твой личный доступ активен до <code>{expires_str}</code>.\n\n"
                f"<b>Твоя личная ссылка-подписка:</b>\n"
                f"<code>{updated_member.vpn_sub_url}</code>",
                reply_markup=my_vpn_kb(has_active=True),
            )
            try:
                member_label = (
                    f"@{message.from_user.username}"
                    if message.from_user.username
                    else message.from_user.full_name
                )
                await message.bot.send_message(
                    owner.user_id,
                    f"<b>{settings.brand_name} FAMILY</b>\n"
                    f"К твоей группе присоединился <b>{member_label}</b> — личный ключ уже выдан.",
                )
            except Exception:
                pass
            return
        except ValueError as exc:
            await message.answer(f"{exc}")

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
