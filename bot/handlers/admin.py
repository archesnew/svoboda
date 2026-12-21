from __future__ import annotations

import asyncio

from aiogram import Router
from aiogram.filters import Command, CommandObject
from aiogram.types import Message

from bot.config import Settings
from bot.database.db import Database
from bot.services.subscription import SubscriptionService

router = Router(name="admin")


def _is_admin(message: Message, settings: Settings) -> bool:
    return bool(message.from_user and message.from_user.id in settings.admin_ids)


@router.message(Command("admin"))
async def cmd_admin(message: Message, db: Database, settings: Settings) -> None:
    if not _is_admin(message, settings):
        return

    stats = await db.get_admin_stats()
    mode = "🧪 ДЕМО (без VPS)" if settings.vpn_demo_mode else "🚀 БОЕВОЙ (3X-UI)"

    await message.answer(
        f"🛠 <b>Админ-панель {settings.brand_name}</b>\n"
        f"Режим: {mode}\n\n"
        f"👤 Всего пользователей: <b>{stats['total_users']}</b>\n"
        f"🟢 Активных подписок: <b>{stats['active_subs']}</b>\n"
        f"💳 Успешных оплат: <b>{stats['paid_count']}</b>\n"
        f"💰 Выручка: <b>{stats['revenue_rub']} ₽</b>\n\n"
        "<b>Команды:</b>\n"
        "<code>/grant USER_ID ДНЕЙ</code> — выдать/продлить VPN вручную\n"
        "<code>/addpromo КОД ДНЕЙ [ЛИМИТ]</code> — создать промокод (0 = безлимит)\n"
        "<code>/promos</code> — список активных промокодов\n"
        "<code>/broadcast Текст</code> — рассылка всем пользователям"
    )


@router.message(Command("grant"))
async def cmd_grant(
    message: Message,
    command: CommandObject,
    db: Database,
    sub_service: SubscriptionService,
    settings: Settings,
) -> None:
    if not _is_admin(message, settings):
        return

    if not command.args:
        await message.answer("Использование: <code>/grant USER_ID ДНЕЙ</code>")
        return

    parts = command.args.split()
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        await message.answer("Использование: <code>/grant USER_ID ДНЕЙ</code>")
        return

    target_id = int(parts[0])
    days = int(parts[1])

    user = await db.get_user(target_id)
    if not user:
        await message.answer(f"Пользователь <code>{target_id}</code> ещё не запускал бота.")
        return

    updated = await sub_service.grant_days(target_id, days)
    expires_str = updated.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if updated.expires_dt else "—"
    await message.answer(
        f"✅ Пользователю <code>{target_id}</code> добавлено <b>+{days} дн.</b>\n"
        f"Новая дата окончания: <code>{expires_str}</code>"
    )
    try:
        await message.bot.send_message(
            target_id,
            f"🎁 Администратор начислил вам <b>+{days} дн.</b> VPN!\n"
            f"Подписка активна до: <code>{expires_str}</code>\n"
            f"Ссылка-подписка:\n<code>{updated.vpn_sub_url}</code>",
        )
    except Exception:
        pass


@router.message(Command("broadcast"))
async def cmd_broadcast(
    message: Message,
    command: CommandObject,
    db: Database,
    settings: Settings,
) -> None:
    if not _is_admin(message, settings):
        return
    if not command.args:
        await message.answer("Использование: <code>/broadcast Текст сообщения</code>")
        return

    user_ids = await db.get_all_user_ids()
    sent = 0
    failed = 0
    status_msg = await message.answer(f"📣 Начинаю рассылку на {len(user_ids)} пользователей...")

    for uid in user_ids:
        try:
            await message.bot.send_message(uid, command.args)
            sent += 1
        except Exception:
            failed += 1
        await asyncio.sleep(0.05)

    await status_msg.edit_text(
        f"✅ Рассылка завершена.\nДоставлено: <b>{sent}</b>\nОшибок/блокировок: <b>{failed}</b>"
    )


@router.message(Command("addpromo"))
async def cmd_addpromo(
    message: Message,
    command: CommandObject,
    db: Database,
    settings: Settings,
) -> None:
    if not _is_admin(message, settings):
        return
    if not command.args:
        await message.answer("Использование: <code>/addpromo КОД ДНЕЙ [ЛИМИТ]</code>")
        return

    parts = command.args.split()
    if len(parts) not in (2, 3) or not parts[1].isdigit():
        await message.answer("Использование: <code>/addpromo КОД ДНЕЙ [ЛИМИТ]</code>")
        return

    code = parts[0].strip().upper()
    bonus_days = int(parts[1])
    max_uses = int(parts[2]) if len(parts) == 3 and parts[2].isdigit() else 1

    await db.create_promo_code(code=code, bonus_days=bonus_days, max_uses=max_uses)
    limit_str = "безлимит" if max_uses == 0 else str(max_uses)
    await message.answer(
        f"✅ Промокод <code>{code}</code> создан!\n"
        f"Бонус: <b>+{bonus_days} дн.</b> | Лимит активаций: <b>{limit_str}</b>"
    )


@router.message(Command("promos"))
async def cmd_promos(message: Message, db: Database, settings: Settings) -> None:
    if not _is_admin(message, settings):
        return
    promos = await db.list_promo_codes()
    if not promos:
        await message.answer("Активных промокодов пока нет.\nСоздать: <code>/addpromo КОД ДНЕЙ [ЛИМИТ]</code>")
        return

    lines = ["🎟 <b>Активные промокоды:</b>\n"]
    for p in promos:
        limit_str = "∞" if p["max_uses"] == 0 else str(p["max_uses"])
        lines.append(f"• <code>{p['code']}</code> — <b>+{p['bonus_days']} дн.</b> ({p['used_count']}/{limit_str})")
    await message.answer("\n".join(lines))
