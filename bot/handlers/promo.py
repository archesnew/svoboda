from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.database.db import Database
from bot.keyboards.inline import back_to_menu_kb, my_vpn_kb
from bot.services.subscription import SubscriptionService

router = Router(name="promo")


class PromoStates(StatesGroup):
    waiting_for_code = State()


@router.callback_query(F.data == "promo:enter")
async def cb_promo_enter(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.message:
        return
    await state.set_state(PromoStates.waiting_for_code)
    await callback.message.edit_text(
        "🎟 <b>Активация промокода</b>\n\n"
        "Отправьте промокод сообщением в этот чат:",
        reply_markup=back_to_menu_kb(),
    )
    await callback.answer()


@router.message(PromoStates.waiting_for_code)
async def msg_promo_code(
    message: Message,
    state: FSMContext,
    db: Database,
    sub_service: SubscriptionService,
) -> None:
    if not message.from_user or not message.text:
        return

    code = message.text.strip()
    if code.startswith("/"):
        await state.clear()
        return

    try:
        bonus_days = await db.redeem_promo_code(code, message.from_user.id)
    except ValueError as exc:
        await message.answer(
            f"❌ {exc}\n\nПопробуйте другой код или вернитесь в меню.",
            reply_markup=back_to_menu_kb(),
        )
        return

    await state.clear()
    updated = await sub_service.grant_days(message.from_user.id, bonus_days)
    expires_str = updated.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if updated.expires_dt else "—"
    await message.answer(
        f"🎉 <b>Промокод активирован!</b>\n\n"
        f"Начислено: <b>+{bonus_days} дн.</b> VPN\n"
        f"Действует до: <code>{expires_str}</code>\n\n"
        f"🔗 <b>Ссылка-подписка:</b>\n<code>{updated.vpn_sub_url}</code>",
        reply_markup=my_vpn_kb(has_active=True),
    )
