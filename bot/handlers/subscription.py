from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.types import BufferedInputFile, CallbackQuery

from bot.config import Settings
from bot.database.db import Database
from bot.keyboards.inline import back_to_menu_kb, guide_kb, my_vpn_kb
from bot.services.qr import make_qr_png
from bot.services.subscription import ReferralRewardNotice, SubscriptionService

router = Router(name="subscription")


async def notify_referrer(bot: Bot, notice: ReferralRewardNotice | None) -> None:
    if notice is None:
        return
    parts: list[str] = []
    if notice.bonus_days > 0:
        parts.append(f"<b>+{notice.bonus_days} дн.</b> к вашей VPN-подписке")
    if notice.bonus_rub > 0:
        parts.append(f"<b>+{notice.bonus_rub} ₽</b> на реферальный баланс")
    if not parts:
        return
    try:
        await bot.send_message(
            notice.referrer_id,
            "🎉 <b>Реферальный бонус!</b>\nВам начислено: " + " и ".join(parts) + ".",
        )
    except Exception:
        pass


@router.callback_query(F.data == "trial:activate")
async def cb_activate_trial(
    callback: CallbackQuery,
    sub_service: SubscriptionService,
    settings: Settings,
) -> None:
    if not callback.from_user or not callback.message:
        return

    try:
        result = await sub_service.activate_trial(callback.from_user.id)
    except PermissionError:
        await callback.answer("Пробный период уже использован.", show_alert=True)
        return
    except Exception as exc:
        await callback.answer(f"Ошибка активации: {exc}", show_alert=True)
        return

    await notify_referrer(callback.bot, result.referrer_notice)

    expires_str = result.user.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if result.user.expires_dt else "—"
    demo_note = "\n\n🧪 <i>Сейчас включён демо-режим. После подключения VPS здесь будет реальная рабочая ссылка.</i>" if settings.vpn_demo_mode else ""

    await callback.message.edit_text(
        f"🎉 <b>Пробный период на {result.days_added} дней активирован!</b>\n\n"
        f"Действует до: <code>{expires_str}</code>\n"
        f"Лимит устройств: <b>{settings.xui_limit_ip or 'без лимита'}</b>\n\n"
        f"🔗 <b>Ваша ссылка-подписка</b> (нажмите, чтобы скопировать):\n"
        f"<code>{result.user.vpn_sub_url}</code>"
        f"{demo_note}",
        reply_markup=my_vpn_kb(has_active=True),
    )
    await callback.answer("Триал активирован!")


@router.callback_query(F.data == "sub:my")
async def cb_my_vpn(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    if not callback.from_user or not callback.message:
        return

    user = await db.get_user(callback.from_user.id)
    if not user or not user.is_active:
        await callback.message.edit_text(
            "🔑 <b>Мой VPN</b>\n\n"
            "У вас пока нет активной подписки.\n"
            "Активируйте бесплатный триал на 2 недели или выберите тариф.",
            reply_markup=my_vpn_kb(has_active=False),
        )
        await callback.answer()
        return

    expires_str = user.expires_dt.strftime("%d.%m.%Y %H:%M UTC") if user.expires_dt else "—"
    await callback.message.edit_text(
        f"🔑 <b>Ваш VPN активен</b>\n\n"
        f"📅 Действует до: <code>{expires_str}</code>\n"
        f"📱 Лимит устройств: <b>{settings.xui_limit_ip or 'без лимита'}</b>\n\n"
        f"🔗 <b>Ссылка-подписка</b> (нажмите, чтобы скопировать):\n"
        f"<code>{user.vpn_sub_url}</code>\n\n"
        f"Вставьте эту ссылку в приложение — серверы будут обновляться автоматически.",
        reply_markup=my_vpn_kb(has_active=True),
    )
    await callback.answer()


@router.callback_query(F.data == "sub:qr")
async def cb_vpn_qr(callback: CallbackQuery, db: Database, settings: Settings) -> None:
    if not callback.from_user or not callback.message:
        return

    user = await db.get_user(callback.from_user.id)
    if not user or not user.is_active or not user.vpn_sub_url:
        await callback.answer("Нет активной подписки.", show_alert=True)
        return

    png_bytes = make_qr_png(user.vpn_sub_url)
    photo = BufferedInputFile(png_bytes, filename="svoboda_vpn_qr.png")
    await callback.message.answer_photo(
        photo=photo,
        caption=(
            f"📱 <b>QR-код {settings.brand_name}</b>\n\n"
            "Откройте <b>Happ</b>, <b>v2RayTun</b> или <b>Hiddify</b> → нажмите «+» → «Сканировать QR».\n\n"
            f"<code>{user.vpn_sub_url}</code>"
        ),
        reply_markup=back_to_menu_kb(),
    )
    await callback.answer()


@router.callback_query(F.data == "sub:guide")
async def cb_guide(callback: CallbackQuery) -> None:
    if not callback.message:
        return
    await callback.message.edit_text(
        "📲 <b>Как подключить VPN (за 1 минуту)</b>\n\n"
        "1. Установите приложение по кнопке ниже.\n"
        "2. Откройте раздел «🔑 Мой VPN» и скопируйте <b>ссылку-подписку</b> (или отсканируйте QR-код).\n"
        "3. В приложении нажмите <b>«+» → Добавить из буфера / Подписка</b>.\n"
        "4. Нажмите кнопку подключения — готово!",
        reply_markup=guide_kb(),
    )
    await callback.answer()
