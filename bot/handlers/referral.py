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
        f"<b>{settings.brand_name} FRIENDS</b>\n"
        f"<i>Поделись свободой. Приглашай друзей и зарабатывай.</i>\n\n"
        f"• <b>+{settings.referral_bonus_days} дней</b> за каждого друга, который активирует сервис\n"
        f"• <b>{settings.referral_percent}% с каждой покупки</b> друга на твой баланс\n\n"
        f"<b>Твоя статистика:</b>\n"
        f"• Приглашено: <b>{stats['invited']}</b>\n"
        f"• Активировали сервис: <b>{stats['activated']}</b>\n"
        f"• Получено дней: <b>+{stats['bonus_days']}</b>\n"
        f"• Твой баланс: <b>{stats['balance_rub']} ₽</b> (всего заработано: {stats['total_earned_rub']} ₽)\n\n"
        f"<b>Твоя ссылка:</b>\n"
        f"<code>{ref_link}</code>"
    )
    await callback.message.edit_text(
        text,
        reply_markup=referral_kb(ref_link, stats["balance_rub"], settings.brand_name),
    )
    await callback.answer()
