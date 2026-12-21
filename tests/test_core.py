from __future__ import annotations

import asyncio
import tempfile
import unittest
from pathlib import Path

from bot.config import Settings
from bot.database.db import Database, utcnow_ts
from bot.services.qr import make_qr_png
from bot.services.subscription import SubscriptionService
from bot.services.vpn_panel import MockVPNProvider


class CoreLogicTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        db_file = str(Path(self.tmp_dir.name) / "test.db")
        self.settings = Settings(
            BOT_TOKEN="test:token",
            VPN_DEMO_MODE=True,
            TRIAL_DAYS=14,
            REFERRAL_BONUS_DAYS=10,
            REFERRAL_PERCENT=15,
            DB_PATH=db_file,
        )
        self.db = Database(db_file)
        await self.db.connect()
        self.panel = MockVPNProvider(self.settings)
        self.subs = SubscriptionService(self.db, self.panel, self.settings)

    async def asyncTearDown(self) -> None:
        await self.panel.close()
        await self.db.close()
        self.tmp_dir.cleanup()

    async def test_trial_and_dual_referral_rewards(self) -> None:
        # User 1 (referrer) registers and activates 14-day trial
        u1, is_new1 = await self.db.upsert_user(1001, "alice", "Alice")
        self.assertTrue(is_new1)
        res1 = await self.subs.activate_trial(1001)
        self.assertEqual(res1.days_added, 14)
        self.assertTrue(res1.user.is_active)
        self.assertTrue(res1.user.trial_used)
        u1_initial_expiry = res1.user.expires_at

        # Second trial attempt must fail
        with self.assertRaises(PermissionError):
            await self.subs.activate_trial(1001)

        # User 2 joins via User 1's referral link and activates 14-day trial
        u2, is_new2 = await self.db.upsert_user(2002, "bob", "Bob", referrer_id=1001)
        self.assertTrue(is_new2)
        self.assertEqual(u2.referrer_id, 1001)

        res2 = await self.subs.activate_trial(2002)
        self.assertEqual(res2.days_added, 14)
        self.assertIsNotNone(res2.referrer_notice)
        assert res2.referrer_notice is not None
        self.assertEqual(res2.referrer_notice.referrer_id, 1001)
        self.assertEqual(res2.referrer_notice.bonus_days, 10)

        # User 1 should now have +10 bonus days
        u1_after_invite = await self.db.get_user(1001)
        assert u1_after_invite is not None
        self.assertEqual(u1_after_invite.expires_at - u1_initial_expiry, 10 * 86_400)
        self.assertEqual(u1_after_invite.bonus_days_earned, 10)

        # User 2 buys 1-month plan (149 RUB) -> User 1 gets 15% = 22 RUB on balance
        plan_1m = self.settings.plans["1m"]
        pay_res = await self.subs.apply_paid_plan(2002, plan_1m, amount_rub=plan_1m.price_rub)
        assert pay_res.referrer_notice is not None
        self.assertEqual(pay_res.referrer_notice.bonus_days, 0)  # already paid on trial
        self.assertEqual(pay_res.referrer_notice.bonus_rub, 22)

        stats = await self.db.get_referral_stats(1001)
        self.assertEqual(stats["invited"], 1)
        self.assertEqual(stats["activated"], 1)
        self.assertEqual(stats["bonus_days"], 10)
        self.assertEqual(stats["balance_rub"], 22)

        # Credit more balance to User 1 and buy 1m plan (149 RUB) from referral balance
        await self.db.add_referral_commission(1001, 2002, 200)
        bal_res = await self.subs.buy_with_referral_balance(1001, plan_1m)
        self.assertEqual(bal_res.days_added, 30)
        u1_final = await self.db.get_user(1001)
        assert u1_final is not None
        self.assertEqual(u1_final.balance_rub, 73)

    async def test_promo_codes_and_limits(self) -> None:
        await self.db.upsert_user(3001, "u1", "User 1")
        await self.db.upsert_user(3002, "u2", "User 2")
        await self.db.create_promo_code("svoboda10", bonus_days=10, max_uses=1)

        days = await self.db.redeem_promo_code("SVOBODA10", 3001)
        self.assertEqual(days, 10)

        # Duplicate redemption by same user must fail
        with self.assertRaises(ValueError):
            await self.db.redeem_promo_code("SVOBODA10", 3001)

        # Exceeding max_uses by another user must fail
        with self.assertRaises(ValueError):
            await self.db.redeem_promo_code("SVOBODA10", 3002)

    async def test_expiry_reminders_and_qr(self) -> None:
        png = make_qr_png("https://demo.vpn.local/sub/test123")
        self.assertTrue(png.startswith(b"\x89PNG"))

        now = utcnow_ts()
        await self.db.upsert_user(4001, "exp3", "Exp3")
        await self.db.upsert_user(4002, "exp1", "Exp1")
        await self.db.upsert_user(4003, "exp0", "Exp0")

        await self.db.update_subscription(4001, "u1", "s1", "https://sub/1", now + 2 * 86_400)
        await self.db.update_subscription(4002, "u2", "s2", "https://sub/2", now + 12 * 3600)
        await self.db.update_subscription(4003, "u3", "s3", "https://sub/3", now - 3600)

        reminders = await self.db.get_expiry_reminders(now_ts=now)
        got = {(u.user_id, kind) for u, kind in reminders}
        self.assertEqual(got, {(4001, "3d"), (4002, "1d"), (4003, "expired")})

        for u, kind in reminders:
            await self.db.mark_expiry_notified(u.user_id, kind, u.expires_at)

        # Second check should return nothing for same expires_at
        self.assertEqual(await self.db.get_expiry_reminders(now_ts=now), [])

    async def test_family_invite_links_and_kick(self) -> None:
        await self.db.upsert_user(5001, "owner", "Owner")
        await self.db.upsert_user(5002, "member1", "Member 1")

        # Owner buys SVOBODA FAMILY
        fam_plan = self.settings.plans["family_1m"]
        res = await self.subs.apply_paid_plan(5001, fam_plan, amount_rub=fam_plan.price_rub)
        self.assertEqual(res.user.subscription_tier, "family")

        group = await self.db.ensure_family_group(5001)
        token = group["invite_token"]

        # Member joins via invite token and gets personal VPN key
        member, owner = await self.subs.join_family_by_token(5002, token)
        self.assertEqual(owner.user_id, 5001)
        self.assertTrue(member.is_active)
        self.assertIsNotNone(member.vpn_sub_url)
        self.assertNotEqual(member.vpn_uuid, owner.vpn_uuid)
        self.assertEqual(member.expires_at, owner.expires_at)

        # Duplicate join must fail
        with self.assertRaises(ValueError):
            await self.subs.join_family_by_token(5002, token)

        # Owner kicks member -> access revoked
        kicked = await self.subs.kick_family_member(5001, 5002)
        self.assertTrue(kicked)
        member_after = await self.db.get_user(5002)
        assert member_after is not None
        self.assertFalse(member_after.is_active)

        # Rotate token -> old token rejected
        new_token = await self.db.rotate_family_token(5001)
        self.assertNotEqual(new_token, token)
        with self.assertRaises(ValueError):
            await self.subs.join_family_by_token(5002, token)


if __name__ == "__main__":
    unittest.main()
