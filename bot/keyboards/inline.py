from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo

from bot.config import Plan, Settings
from bot.database.db import UserRecord

COUNTRIES: dict[str, dict[str, str]] = {
    "NL": {"name": "Нидерланды", "city": "Амстердам", "ping": "34 мс"},
    "DE": {"name": "Германия", "city": "Франкфурт", "ping": "39 мс"},
    "FI": {"name": "Финляндия", "city": "Хельсинки", "ping": "28 мс"},
    "US": {"name": "США", "city": "Нью-Йорк", "ping": "112 мс"},
    "JP": {"name": "Япония", "city": "Токио", "ping": "148 мс"},
}


def main_menu_kb(user: UserRecord, settings: Settings) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if settings.webapp_url.strip():
        rows.append(
            [
                InlineKeyboardButton(
                    text="Открыть SVOBODA",
                    web_app=WebAppInfo(url=settings.webapp_url.strip()),
                )
            ]
        )

    if not user.trial_used:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"Попробовать бесплатно ({settings.trial_days} дней)",
                    callback_data="trial:activate",
                )
            ]
        )

    country = COUNTRIES.get(user.preferred_country, COUNTRIES["NL"])
    rows.append(
        [
            InlineKeyboardButton(text="Настроить VPN", callback_data="sub:my"),
            InlineKeyboardButton(text="SVOBODA PLUS", callback_data="plans:list"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text=f"Локация: {country['name']}", callback_data="country:menu"),
            InlineKeyboardButton(
                text=f"Друзья (+{settings.referral_bonus_days} дн.)",
                callback_data="ref:menu",
            ),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text="Профиль", callback_data="profile:menu"),
            InlineKeyboardButton(text="Промокод", callback_data="promo:enter"),
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(text="Инструкция", callback_data="sub:guide"),
            InlineKeyboardButton(
                text="Поддержка",
                url=f"https://t.me/{settings.support_username.lstrip('@')}",
            ),
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def countries_kb(current_code: str) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    for code, info in COUNTRIES.items():
        prefix = "● " if code == current_code else "○ "
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{prefix}{info['name']} · {info['city']} ({info['ping']})",
                    callback_data=f"country:set:{code}",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def profile_kb(settings: Settings) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Семья (FAMILY)", callback_data="family:menu"),
                InlineKeyboardButton(text="Устройства", callback_data="profile:devices"),
            ],
            [
                InlineKeyboardButton(text="История оплат", callback_data="profile:payments"),
                InlineKeyboardButton(text="Промокод", callback_data="promo:enter"),
            ],
            [
                InlineKeyboardButton(text="Подарить подписку", callback_data="profile:gift"),
                InlineKeyboardButton(text="Инструкции", callback_data="sub:guide"),
            ],
            [
                InlineKeyboardButton(
                    text="Поддержка",
                    url=f"https://t.me/{settings.support_username.lstrip('@')}",
                ),
                InlineKeyboardButton(text="О сервисе", callback_data="profile:about"),
            ],
            [InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")],
        ]
    )


def back_to_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")]]
    )


def my_vpn_kb(has_active: bool) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if has_active:
        rows.append([InlineKeyboardButton(text="📱 QR-код для подключения", callback_data="sub:qr")])
        rows.append([InlineKeyboardButton(text="📲 Как подключиться", callback_data="sub:guide")])
        rows.append([InlineKeyboardButton(text="🔄 Продлить подписку", callback_data="plans:list")])
    else:
        rows.append([InlineKeyboardButton(text="💳 Выбрать тариф", callback_data="plans:list")])
    rows.append([InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def guide_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🍎 Happ (iPhone / iPad)",
                    url="https://apps.apple.com/app/happ-proxy-utility/id6504287215",
                ),
                InlineKeyboardButton(
                    text="🍎 v2RayTun (iOS)",
                    url="https://apps.apple.com/app/v2raytun/id6476628951",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="🤖 Happ (Android)",
                    url="https://play.google.com/store/apps/details?id=com.happproxy",
                ),
                InlineKeyboardButton(
                    text="🤖 v2RayTun (Android)",
                    url="https://play.google.com/store/apps/details?id=com.v2raytun.android",
                ),
            ],
            [
                InlineKeyboardButton(
                    text="💻 Hiddify (Windows / macOS / Linux)",
                    url="https://github.com/hiddify/hiddify-app/releases/latest",
                )
            ],
            [InlineKeyboardButton(text="🔑 Мой VPN", callback_data="sub:my")],
            [InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")],
        ]
    )


def expiry_reminder_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔄 Продлить подписку", callback_data="plans:list")],
            [InlineKeyboardButton(text="🔑 Мой VPN", callback_data="sub:my")],
        ]
    )


def plans_kb(settings: Settings, tier: str = "plus") -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = [
        [
            InlineKeyboardButton(
                text=("● PLUS" if tier == "plus" else "○ PLUS"),
                callback_data="plans:tier:plus",
            ),
            InlineKeyboardButton(
                text=("● FAMILY" if tier == "family" else "○ FAMILY"),
                callback_data="plans:tier:family",
            ),
            InlineKeyboardButton(
                text=("● TEAM" if tier == "team" else "○ TEAM"),
                callback_data="plans:tier:team",
            ),
        ]
    ]
    if tier == "team":
        rows.append([InlineKeyboardButton(text="Подключить команду →", callback_data="team:request")])
        rows.append(
            [
                InlineKeyboardButton(
                    text="Написать в SVOBODA CARE",
                    url=f"https://t.me/{settings.support_username.lstrip('@')}",
                )
            ]
        )
    else:
        for plan in settings.plans.values():
            if plan.tier != tier:
                continue
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"{plan.title} — {plan.price_rub} ₽ / {plan.price_stars} ⭐",
                        callback_data=f"plan:select:{plan.code}",
                    )
                ]
            )
        if tier == "family":
            rows.append([InlineKeyboardButton(text="Управление группой FAMILY", callback_data="family:menu")])
        rows.append([InlineKeyboardButton(text="Ввести промокод", callback_data="promo:enter")])

    rows.append([InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def payment_methods_kb(
    plan: Plan,
    user: UserRecord,
    settings: Settings,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []

    if user.balance_rub >= plan.price_rub:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"💰 Оплатить с реф. баланса ({user.balance_rub} ₽)",
                    callback_data=f"pay:balance:{plan.code}",
                )
            ]
        )

    rows.append(
        [
            InlineKeyboardButton(
                text=f"💳 Карта РФ / СБП (pay.file-storager.ru) — {plan.price_rub} ₽",
                callback_data=f"pay:filestorager:{plan.code}",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=f"⭐ Telegram Stars — {plan.price_stars} ⭐",
                callback_data=f"pay:stars:{plan.code}",
            )
        ]
    )
    rows.append(
        [
            InlineKeyboardButton(
                text=f"🪙 Криптовалюта (CryptoBot) — {plan.price_rub} ₽",
                callback_data=f"pay:cryptobot:{plan.code}",
            )
        ]
    )
    rows.append([InlineKeyboardButton(text="◀️ К тарифам", callback_data="plans:list")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def external_invoice_kb(pay_url: str, provider: str, external_id: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="💸 Перейти к оплате", url=pay_url)],
            [
                InlineKeyboardButton(
                    text="✅ Я оплатил — проверить",
                    callback_data=f"pay:check:{provider}:{external_id}",
                )
            ],
            [InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")],
        ]
    )


def referral_kb(ref_link: str, balance_rub: int, brand_name: str = "SVOBODA") -> InlineKeyboardMarkup:
    share_text = f"Делюсь свободой — попробуй {brand_name} VPN, первые 14 дней бесплатно:"
    share_url = f"https://t.me/share/url?url={ref_link}&text={share_text}"
    rows = [
        [InlineKeyboardButton(text="Пригласить друзей ↗", url=share_url)],
        [
            InlineKeyboardButton(text="Вывести", callback_data="ref:withdraw"),
            InlineKeyboardButton(text="История", callback_data="ref:history"),
        ],
    ]
    if balance_rub > 0:
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"Продлить с баланса ({balance_rub} ₽)",
                    callback_data="plans:list",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="◀️ В главное меню", callback_data="menu:home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
