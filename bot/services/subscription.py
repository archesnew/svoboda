from __future__ import annotations

from dataclasses import dataclass

from bot.config import Plan, Settings
from bot.database.db import Database, UserRecord, utcnow_ts
from bot.services.vpn_panel import VPNPanel

SECONDS_IN_DAY = 86_400


@dataclass
class ReferralRewardNotice:
    referrer_id: int
    bonus_days: int = 0
    bonus_rub: int = 0


@dataclass
class ActivationResult:
    user: UserRecord
    days_added: int
    referrer_notice: ReferralRewardNotice | None = None


class SubscriptionService:
    def __init__(self, db: Database, panel: VPNPanel, settings: Settings) -> None:
        self.db = db
        self.panel = panel
        self.settings = settings

    async def grant_days(
        self,
        user_id: int,
        days: int,
        mark_trial_used: bool = False,
    ) -> UserRecord:
        user = await self.db.get_user(user_id)
        if user is None:
            raise ValueError(f"User {user_id} not found")

        now = utcnow_ts()
        base_ts = max(user.expires_at, now)
        new_expires_at = base_ts + days * SECONDS_IN_DAY

        vpn_info = await self.panel.upsert_client(
            user_id=user_id,
            expires_at=new_expires_at,
            existing_uuid=user.vpn_uuid,
            existing_sub_id=user.vpn_sub_id,
        )
        return await self.db.update_subscription(
            user_id=user_id,
            vpn_uuid=vpn_info.vpn_uuid,
            vpn_sub_id=vpn_info.sub_id,
            vpn_sub_url=vpn_info.sub_url,
            expires_at=vpn_info.expires_at,
            mark_trial_used=mark_trial_used,
        )

    async def activate_trial(self, user_id: int) -> ActivationResult:
        user = await self.db.get_user(user_id)
        if user is None:
            raise ValueError(f"User {user_id} not found")
        if user.trial_used:
            raise PermissionError("Trial already used")

        updated_user = await self.grant_days(
            user_id=user_id,
            days=self.settings.trial_days,
            mark_trial_used=True,
        )
        notice = await self._maybe_reward_referrer_days(updated_user)
        return ActivationResult(
            user=updated_user,
            days_added=self.settings.trial_days,
            referrer_notice=notice,
        )

    async def apply_paid_plan(
        self,
        user_id: int,
        plan: Plan,
        amount_rub: int,
    ) -> ActivationResult:
        updated_user = await self.grant_days(user_id=user_id, days=plan.days)

        notice: ReferralRewardNotice | None = None
        if updated_user.referrer_id:
            days_notice = await self._maybe_reward_referrer_days(updated_user)
            bonus_days = days_notice.bonus_days if days_notice else 0

            commission = max(1, (amount_rub * self.settings.referral_percent) // 100)
            await self.db.add_referral_commission(
                referrer_id=updated_user.referrer_id,
                referred_id=user_id,
                amount_rub=commission,
            )
            notice = ReferralRewardNotice(
                referrer_id=updated_user.referrer_id,
                bonus_days=bonus_days,
                bonus_rub=commission,
            )

        return ActivationResult(
            user=updated_user,
            days_added=plan.days,
            referrer_notice=notice,
        )

    async def buy_with_referral_balance(
        self,
        user_id: int,
        plan: Plan,
    ) -> ActivationResult:
        ok = await self.db.deduct_balance(user_id, plan.price_rub)
        if not ok:
            raise ValueError("Insufficient referral balance")

        updated_user = await self.grant_days(user_id=user_id, days=plan.days)
        notice = await self._maybe_reward_referrer_days(updated_user)
        return ActivationResult(
            user=updated_user,
            days_added=plan.days,
            referrer_notice=notice,
        )

    async def _maybe_reward_referrer_days(
        self,
        user: UserRecord,
    ) -> ReferralRewardNotice | None:
        if not user.referrer_id or user.referral_bonus_paid:
            return None

        bonus_days = self.settings.referral_bonus_days
        if bonus_days <= 0:
            return None

        await self.grant_days(user_id=user.referrer_id, days=bonus_days)
        await self.db.mark_referral_bonus_paid(
            referred_id=user.user_id,
            referrer_id=user.referrer_id,
            bonus_days=bonus_days,
        )
        return ReferralRewardNotice(
            referrer_id=user.referrer_id,
            bonus_days=bonus_days,
        )
