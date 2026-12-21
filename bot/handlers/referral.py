from __future__ import annotations

from aiogram import F, Router
from aiogram.types import CallbackQuery

from bot.config import Settings
from bot.database.db import Database
from bot.keyboards.inline import referral_kb

router = Router(name="referral")


@router.callback_query(F.data == "ref:menu")
async def cb_referral_menu(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message:
        return

    me = await callback.bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{callback.from_user.id}"
    stats = await db.get_referral_stats(callback.from_user.id)

    text = (
        f"👥 <b>Реферальная программа {settings.brand_name}</b>\n\n"
        f"Приглашайте друзей и получайте сразу <b>два бонуса</b>:\n"
        f"1. 🎁 <b>+{settings.referral_bonus_days} дней VPN</b> за каждого друга, который активирует триал или тариф.\n"
        f"2. 💰 <b>{settings.referral_percent}% с каждой оплаты</b> друга — на ваш баланс (можно тратить на продление VPN).\n\n"
        f"📊 <b>Ваша статистика:</b>\n"
        f"• Перешли по ссылке: <b>{stats['invited']}</b>\n"
        f"• Активировали VPN: <b>{stats['activated']}</b>\n"
        f"• Получено бонусных дней: <b>+{stats['bonus_days']} дн.</b>\n"
        f"• Текущий баланс: <b>{stats['balance_rub']} ₽</b> (всего заработано: {stats['total_earned_rub']} ₽)\n\n"
        f"🔗 <b>Ваша ссылка для приглашений:</b>\n"
        f"<code>{ref_link}</code>"
    )
    await callback.message.edit_text(
        text,
        reply_markup=referral_kb(ref_link, stats["balance_rub"], settings.brand_name),
    )
    await callback.answer()
