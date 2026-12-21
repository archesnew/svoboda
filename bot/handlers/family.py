from __future__ import annotations

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from bot.config import Settings
from bot.database.db import Database, UserRecord
from bot.keyboards.inline import back_to_menu_kb
from bot.services.subscription import SubscriptionService

router = Router(name="family")


class TeamStates(StatesGroup):
    waiting_for_details = State()


def _family_manage_kb(
    invite_link: str,
    members: list[UserRecord],
    brand_name: str,
) -> InlineKeyboardMarkup:
    share_text = f"Присоединяйся к моей группе {brand_name} FAMILY — бесплатный доступ и личный ключ:"
    share_url = f"https://t.me/share/url?url={invite_link}&text={share_text}"
    rows: list[list[InlineKeyboardButton]] = [
        [InlineKeyboardButton(text="Отправить приглашение ↗", url=share_url)],
    ]
    for m in members:
        label = f"@{m.username}" if m.username else (m.full_name or str(m.user_id))
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"Исключить: {label}",
                    callback_data=f"family:kick:{m.user_id}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="Обновить ссылку-приглашение", callback_data="family:rotate")])
    rows.append([InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_family_view(
    callback: CallbackQuery,
    db: Database,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message:
        return
    uid = callback.from_user.id
    user = await db.get_user(uid)
    if not user:
        await callback.answer("Нажми /start", show_alert=True)
        return

    # Check if user is an invited member of someone else's FAMILY group
    owner_id = await db.get_user_family_owner(uid)
    if owner_id is not None:
        owner = await db.get_user(owner_id)
        owner_label = f"@{owner.username}" if (owner and owner.username) else "владельца группы"
        expires_str = user.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if user.expires_dt else "—"
        await callback.message.edit_text(
            f"<b>{settings.brand_name} FAMILY</b>\n\n"
            f"Ты подключён к семейной группе ({owner_label}).\n"
            f"Доступ активен до: <code>{expires_str}</code>\n\n"
            "У тебя свой личный ключ — его можно найти в разделе «Настроить VPN».",
            reply_markup=back_to_menu_kb(),
        )
        return

    if not user.is_active or user.subscription_tier != "family":
        await callback.message.edit_text(
            f"<b>{settings.brand_name} FAMILY</b>\n\n"
            "Семейная подписка позволяет пригласить до <b>4 близких или друзей</b> (всего 5 человек, до 10 устройств).\n\n"
            "• У каждого участника — <b>свой личный ключ</b>\n"
            "• Приглашение по одной ссылке в Telegram\n"
            "• Можно исключить участника и пригласить другого в 1 клик\n\n"
            "Перейди на SVOBODA FAMILY в разделе тарифов, чтобы открыть управление группой.",
            reply_markup=InlineKeyboardMarkup(
                inline_keyboard=[
                    [InlineKeyboardButton(text="Открыть тарифы FAMILY", callback_data="plans:tier:family")],
                    [InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")],
                ]
            ),
        )
        return

    group = await db.ensure_family_group(uid, max_members=5)
    members = await db.get_family_members(uid)
    me = await callback.bot.get_me()
    invite_link = f"https://t.me/{me.username}?start=fam_{group['invite_token']}"
    used_slots = 1 + len(members)
    max_slots = int(group["max_members"])

    if members:
        member_lines = "\n".join(
            f"• {m.full_name or 'Пользователь'} ({'@' + m.username if m.username else m.user_id})"
            for m in members
        )
    else:
        member_lines = "• Пока никого — отправь ссылку ниже, чтобы пригласить близких или друзей"

    await callback.message.edit_text(
        f"<b>{settings.brand_name} FAMILY</b>\n\n"
        f"Участники: <b>{used_slots} из {max_slots}</b> (включая тебя)\n"
        f"{member_lines}\n\n"
        f"<b>Ссылка-приглашение</b> (нажми, чтобы скопировать):\n"
        f"<code>{invite_link}</code>\n\n"
        "Любой, кто перейдёт по ссылке, получит свой личный ключ до окончания твоей подписки.",
        reply_markup=_family_manage_kb(invite_link, members, settings.brand_name),
    )


@router.callback_query(F.data == "family:menu")
async def cb_family_menu(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    await _render_family_view(callback, db, settings)
    await callback.answer()


@router.callback_query(F.data == "family:rotate")
async def cb_family_rotate(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    if not callback.from_user:
        return
    await db.rotate_family_token(callback.from_user.id)
    await _render_family_view(callback, db, settings)
    await callback.answer("Новая ссылка-приглашение создана!")


@router.callback_query(F.data.startswith("family:kick:"))
async def cb_family_kick(
    callback: CallbackQuery,
    db: Database,
    sub_service: SubscriptionService,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.data:
        return
    raw_id = callback.data.split(":")[-1]
    if not raw_id.isdigit():
        await callback.answer("Неверный ID участника.", show_alert=True)
        return

    member_id = int(raw_id)
    removed = await sub_service.kick_family_member(callback.from_user.id, member_id)
    if not removed:
        await callback.answer("Участник не найден в группе.", show_alert=True)
        return

    try:
        await callback.bot.send_message(
            member_id,
            f"Доступ в группе <b>{settings.brand_name} FAMILY</b> был завершён владельцем.\n"
            "Ты всегда можешь оформить личную подписку SVOBODA PLUS.",
        )
    except Exception:
        pass

    await _render_family_view(callback, db, settings)
    await callback.answer("Участник исключён, доступ отозван.")


# --- SVOBODA TEAM (Corporate lead flow) ---
@router.callback_query(F.data == "team:request")
async def cb_team_request(callback: CallbackQuery, state: FSMContext) -> None:
    if not callback.message:
        return
    await state.set_state(TeamStates.waiting_for_details)
    await callback.message.edit_text(
        "<b>Заявка на SVOBODA TEAM</b>\n\n"
        "Напиши одним сообщением:\n"
        "• сколько человек в команде\n"
        "• какие страны нужны (или «посоветуйте»)\n"
        "• удобный контакт для связи\n\n"
        "Мы ответим в ближайшее время и подготовим выделенный сервер.",
        reply_markup=back_to_menu_kb(),
    )
    await callback.answer()


@router.message(TeamStates.waiting_for_details)
async def msg_team_details(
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

    req_id = await db.create_team_request(message.from_user.id, details)
    await state.clear()
    await message.answer(
        f"<b>Заявка #{req_id} принята</b>\n\n"
        "Менеджер SVOBODA CARE свяжется с тобой в ближайшее время.",
        reply_markup=back_to_menu_kb(),
    )

    for admin_id in settings.admin_ids:
        try:
            await message.bot.send_message(
                admin_id,
                f"🏢 <b>Новая заявка SVOBODA TEAM #{req_id}</b>\n"
                f"От: <code>{message.from_user.id}</code> (@{message.from_user.username or '—'})\n\n"
                f"{details}",
            )
        except Exception:
            pass
