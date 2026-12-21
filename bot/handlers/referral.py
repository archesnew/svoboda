from __future__ import annotations

from datetime import datetime, timezone

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message

from bot.config import Settings
from bot.database.db import Database
from bot.keyboards.inline import back_to_menu_kb, referral_kb

router = Router(name="referral")

MIN_WITHDRAW_RUB = 1000


class WithdrawStates(StatesGroup):
    waiting_for_details = State()


@router.callback_query(F.data == "ref:menu")
async def cb_referral_menu(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message:
        return
    await state.clear()

    me = await callback.bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{callback.from_user.id}"
    stats = await db.get_referral_stats(callback.from_user.id)

    text = (
        f"<b>{settings.brand_name} FRIENDS</b>\n"
        f"<i>Поделись свободой. Приглашай друзей и зарабатывай.</i>\n\n"
        f"• <b>+{settings.referral_bonus_days} дней</b> за каждого друга, который активирует сервис\n"
        f"• <b>{settings.referral_percent}% с каждой покупки</b> друга на твой баланс\n"
        f"• Вывод от <b>{MIN_WITHDRAW_RUB} ₽</b> или оплата подписки с баланса\n\n"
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


@router.callback_query(F.data == "ref:history")
async def cb_referral_history(callback: CallbackQuery, db: Database) -> None:
    if not callback.from_user or not callback.message:
        return
    events = await db.get_user_referral_events(callback.from_user.id, limit=12)
    if not events:
        text = "<b>История SVOBODA FRIENDS</b>\n\nПока начислений нет — пригласи первого друга по своей ссылке."
    else:
        lines = ["<b>История SVOBODA FRIENDS</b>\n"]
        for ev in events:
            dt_str = datetime.fromtimestamp(ev["created_at"], tz=timezone.utc).strftime("%d.%m.%Y")
            if ev["bonus_days"] > 0:
                lines.append(f"• {dt_str} — Бонус за друга: <b>+{ev['bonus_days']} дн.</b>")
            if ev["bonus_rub"] > 0:
                lines.append(f"• {dt_str} — Комиссия с покупки: <b>+{ev['bonus_rub']} ₽</b>")
        text = "\n".join(lines)

    await callback.message.edit_text(text, reply_markup=back_to_menu_kb())
    await callback.answer()


@router.callback_query(F.data == "ref:withdraw")
async def cb_referral_withdraw(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
) -> None:
    if not callback.from_user or not callback.message:
        return
    user = await db.get_user(callback.from_user.id)
    balance = user.balance_rub if user else 0

    if balance < MIN_WITHDRAW_RUB:
        left = MIN_WITHDRAW_RUB - balance
        await callback.answer(
            f"До вывода осталось {left} ₽ (минимум — {MIN_WITHDRAW_RUB} ₽).",
            show_alert=True,
        )
        return

    await state.set_state(WithdrawStates.waiting_for_details)
    await callback.message.edit_text(
        f"<b>Вывод средств SVOBODA FRIENDS</b>\n\n"
        f"Доступно к выводу: <b>{balance} ₽</b>\n\n"
        "Отправь одним сообщением реквизиты для вывода (например, номер телефона и банк для СБП, или номер карты):",
        reply_markup=back_to_menu_kb(),
    )
    await callback.answer()


@router.message(WithdrawStates.waiting_for_details)
async def msg_withdraw_details(
    message: Message,
    state: FSMContext,
    db: Database,
    settings: Settings,
) -> None:
    if not message.from_user or not message.text:
        return
    details = message.text.strip()
    if details.startswith("/"):
        await state.clear()
        return

    user = await db.get_user(message.from_user.id)
    if not user or user.balance_rub < MIN_WITHDRAW_RUB:
        await state.clear()
        await message.answer("Недостаточно средств для вывода.", reply_markup=back_to_menu_kb())
        return

    amount = user.balance_rub
    try:
        req_id = await db.create_withdrawal(
            user_id=user.user_id,
            amount_rub=amount,
            payout_details=details,
            min_amount=MIN_WITHDRAW_RUB,
        )
    except ValueError as exc:
        await message.answer(str(exc), reply_markup=back_to_menu_kb())
        await state.clear()
        return

    await state.clear()
    await message.answer(
        f"<b>Заявка #{req_id} принята</b>\n\n"
        f"Сумма: <b>{amount} ₽</b>\n"
        f"Реквизиты: <code>{details}</code>\n\n"
        "Сообщим, когда перевод будет готов.",
        reply_markup=back_to_menu_kb(),
    )

    for admin_id in settings.admin_ids:
        try:
            await message.bot.send_message(
                admin_id,
                f"💸 <b>Новая заявка на вывод #{req_id}</b>\n"
                f"Пользователь: <code>{user.user_id}</code> (@{user.username or '—'})\n"
                f"Сумма: <b>{amount} ₽</b>\n"
                f"Реквизиты: <code>{details}</code>",
            )
        except Exception:
            pass
