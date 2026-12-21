from __future__ import annotations

from dataclasses import dataclass
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


@dataclass(frozen=True)
class Plan:
    code: str
    title: str
    days: int
    price_rub: int
    price_stars: int
    tier: str = "plus"
    limit_ip: int = 3


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Telegram
    bot_token: str = Field(default="")
    bot_proxy: str = Field(default="")
    webapp_url: str = Field(default="")
    admin_ids_raw: str = Field(default="", alias="ADMIN_IDS")
    brand_name: str = Field(default="SVOBODA")
    support_username: str = Field(default="@svoboda_care")

    # VPN / 3X-UI
    vpn_demo_mode: bool = Field(default=True)
    xui_base_url: str = Field(default="")
    xui_username: str = Field(default="")
    xui_password: str = Field(default="")
    xui_inbound_id: int = Field(default=1)
    xui_sub_base_url: str = Field(default="https://demo.vpn.local/sub")
    xui_limit_ip: int = Field(default=3)
    xui_total_gb: int = Field(default=0)

    # Trial & Referral (SVOBODA FRIENDS)
    trial_days: int = Field(default=14)
    referral_bonus_days: int = Field(default=10)
    referral_percent: int = Field(default=15)

    # Plans (SVOBODA PLUS — up to 3 devices)
    plan_1m_rub: int = Field(default=149)
    plan_1m_stars: int = Field(default=85)
    plan_3m_rub: int = Field(default=349)
    plan_3m_stars: int = Field(default=195)
    plan_6m_rub: int = Field(default=599)
    plan_6m_stars: int = Field(default=330)
    plan_12m_rub: int = Field(default=999)
    plan_12m_stars: int = Field(default=550)

    # Plans (SVOBODA FAMILY — up to 10 devices)
    family_limit_ip: int = Field(default=10)
    family_1m_rub: int = Field(default=299)
    family_1m_stars: int = Field(default=165)
    family_3m_rub: int = Field(default=749)
    family_3m_stars: int = Field(default=415)
    family_6m_rub: int = Field(default=1290)
    family_6m_stars: int = Field(default=715)
    family_12m_rub: int = Field(default=2190)
    family_12m_stars: int = Field(default=1215)

    # Payments
    cryptobot_token: str = Field(default="")
    cryptobot_api_url: str = Field(default="https://pay.crypt.bot/api")

    filestorager_api_url: str = Field(default="https://pay.file-storager.ru")
    filestorager_shop_id: str = Field(default="")
    filestorager_api_key: str = Field(default="")

    # Storage
    db_path: str = Field(default="data/vpn_bot.db")

    @property
    def admin_ids(self) -> set[int]:
        ids: set[int] = set()
        for part in self.admin_ids_raw.split(","):
            part = part.strip()
            if part.isdigit():
                ids.add(int(part))
        return ids

    @property
    def plans(self) -> dict[str, Plan]:
        plus_ip = self.xui_limit_ip or 3
        fam_ip = self.family_limit_ip or 10
        return {
            "1m": Plan("1m", "1 месяц", 30, self.plan_1m_rub, self.plan_1m_stars, "plus", plus_ip),
            "3m": Plan("3m", "3 месяца", 90, self.plan_3m_rub, self.plan_3m_stars, "plus", plus_ip),
            "6m": Plan("6m", "6 месяцев", 180, self.plan_6m_rub, self.plan_6m_stars, "plus", plus_ip),
            "12m": Plan("12m", "1 год", 365, self.plan_12m_rub, self.plan_12m_stars, "plus", plus_ip),
            "family_1m": Plan("family_1m", "FAMILY · 1 месяц", 30, self.family_1m_rub, self.family_1m_stars, "family", fam_ip),
            "family_3m": Plan("family_3m", "FAMILY · 3 месяца", 90, self.family_3m_rub, self.family_3m_stars, "family", fam_ip),
            "family_6m": Plan("family_6m", "FAMILY · 6 месяцев", 180, self.family_6m_rub, self.family_6m_stars, "family", fam_ip),
            "family_12m": Plan("family_12m", "FAMILY · 1 год", 365, self.family_12m_rub, self.family_12m_stars, "family", fam_ip),
        }

    @property
    def cryptobot_enabled(self) -> bool:
        return bool(self.cryptobot_token.strip())

    @property
    def filestorager_enabled(self) -> bool:
        return bool(self.filestorager_shop_id.strip() and self.filestorager_api_key.strip())


def load_settings() -> Settings:
    return Settings()
