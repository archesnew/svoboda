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

        if plan.tier == "family":
            await self.db.set_subscription_tier(user_id, "family")
            await self.db.ensure_family_group(user_id, max_members=5)
            await self._sync_family_members_expiry(user_id, updated_user.expires_at)
            refreshed = await self.db.get_user(user_id)
            if refreshed is not None:
                updated_user = refreshed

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
        if plan.tier == "family":
            await self.db.set_subscription_tier(user_id, "family")
            await self.db.ensure_family_group(user_id, max_members=5)
            await self._sync_family_members_expiry(user_id, updated_user.expires_at)
            refreshed = await self.db.get_user(user_id)
            if refreshed is not None:
                updated_user = refreshed
        notice = await self._maybe_reward_referrer_days(updated_user)
        return ActivationResult(
            user=updated_user,
            days_added=plan.days,
            referrer_notice=notice,
        )

    async def _sync_family_members_expiry(self, owner_id: int, expires_at: int) -> None:
        members = await self.db.get_family_members(owner_id)
        for member in members:
            target_expiry = max(member.expires_at, expires_at)
            vpn_info = await self.panel.upsert_client(
                user_id=member.user_id,
                expires_at=target_expiry,
                existing_uuid=member.vpn_uuid,
                existing_sub_id=member.vpn_sub_id,
            )
            await self.db.update_subscription(
                user_id=member.user_id,
                vpn_uuid=vpn_info.vpn_uuid,
                vpn_sub_id=vpn_info.sub_id,
                vpn_sub_url=vpn_info.sub_url,
                expires_at=vpn_info.expires_at,
            )

    async def join_family_by_token(self, member_id: int, token: str) -> tuple[UserRecord, UserRecord]:
        """Join a SVOBODA FAMILY group by invite token and issue a personal VPN key."""
        group = await self.db.get_family_group_by_token(token)
        if not group:
            raise ValueError("Приглашение недействительно или ссылка была обновлена.")

        owner_id = int(group["owner_id"])
        owner = await self.db.get_user(owner_id)
        if not owner or not owner.is_active or owner.subscription_tier != "family":
            raise ValueError("Подписка SVOBODA FAMILY у владельца сейчас не активна.")

        member = await self.db.get_user(member_id)
        if not member:
            raise ValueError("Пользователь не найден.")

        await self.db.add_family_member(owner_id, member_id)
        target_expiry = max(member.expires_at, owner.expires_at)
        vpn_info = await self.panel.upsert_client(
            user_id=member_id,
            expires_at=target_expiry,
            existing_uuid=member.vpn_uuid,
            existing_sub_id=member.vpn_sub_id,
        )
        updated_member = await self.db.update_subscription(
            user_id=member_id,
            vpn_uuid=vpn_info.vpn_uuid,
            vpn_sub_id=vpn_info.sub_id,
            vpn_sub_url=vpn_info.sub_url,
            expires_at=vpn_info.expires_at,
        )
        return updated_member, owner

    async def kick_family_member(self, owner_id: int, member_id: int) -> bool:
        removed = await self.db.remove_family_member(owner_id, member_id)
        if not removed:
            return False
        member = await self.db.get_user(member_id)
        if member and member.vpn_uuid:
            now = utcnow_ts()
            vpn_info = await self.panel.upsert_client(
                user_id=member_id,
                expires_at=now,
                existing_uuid=member.vpn_uuid,
                existing_sub_id=member.vpn_sub_id,
            )
            await self.db.update_subscription(
                user_id=member_id,
                vpn_uuid=vpn_info.vpn_uuid,
                vpn_sub_id=vpn_info.sub_id,
                vpn_sub_url=vpn_info.sub_url,
                expires_at=now,
            )
        return True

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
