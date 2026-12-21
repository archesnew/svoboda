from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import aiosqlite


def utcnow_ts() -> int:
    return int(datetime.now(timezone.utc).timestamp())


@dataclass
class UserRecord:
    user_id: int
    username: str | None
    full_name: str
    referrer_id: int | None
    referral_bonus_paid: bool
    trial_used: bool
    balance_rub: int
    bonus_days_earned: int
    vpn_uuid: str | None
    vpn_sub_id: str | None
    vpn_sub_url: str | None
    expires_at: int
    created_at: int
    preferred_country: str = "NL"
    subscription_tier: str = "plus"

    @property
    def is_active(self) -> bool:
        return self.expires_at > utcnow_ts() and bool(self.vpn_sub_url)

    @property
    def expires_dt(self) -> datetime | None:
        if self.expires_at <= 0:
            return None
        return datetime.fromtimestamp(self.expires_at, tz=timezone.utc)


class Database:
    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL;")
        await self._conn.execute("PRAGMA foreign_keys=ON;")
        await self._create_tables()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database is not connected")
        return self._conn

    async def _create_tables(self) -> None:
        await self.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT NOT NULL DEFAULT '',
                referrer_id INTEGER,
                referral_bonus_paid INTEGER NOT NULL DEFAULT 0,
                trial_used INTEGER NOT NULL DEFAULT 0,
                balance_rub INTEGER NOT NULL DEFAULT 0,
                bonus_days_earned INTEGER NOT NULL DEFAULT 0,
                vpn_uuid TEXT,
                vpn_sub_id TEXT,
                vpn_sub_url TEXT,
                expires_at INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                provider TEXT NOT NULL,
                external_id TEXT UNIQUE,
                plan_code TEXT NOT NULL,
                amount_rub INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at INTEGER NOT NULL,
                paid_at INTEGER,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            );

            CREATE TABLE IF NOT EXISTS referral_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                referrer_id INTEGER NOT NULL,
                referred_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                bonus_days INTEGER NOT NULL DEFAULT 0,
                bonus_rub INTEGER NOT NULL DEFAULT 0,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS promo_codes (
                code TEXT PRIMARY KEY,
                bonus_days INTEGER NOT NULL,
                max_uses INTEGER NOT NULL DEFAULT 1,
                used_count INTEGER NOT NULL DEFAULT 0,
                is_active INTEGER NOT NULL DEFAULT 1,
                created_at INTEGER NOT NULL
            );

            CREATE TABLE IF NOT EXISTS promo_redemptions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                code TEXT NOT NULL,
                user_id INTEGER NOT NULL,
                redeemed_at INTEGER NOT NULL,
                UNIQUE(code, user_id)
            );

            CREATE TABLE IF NOT EXISTS withdrawals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                amount_rub INTEGER NOT NULL,
                payout_details TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                created_at INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            );

            CREATE TABLE IF NOT EXISTS family_groups (
                owner_id INTEGER PRIMARY KEY,
                invite_token TEXT UNIQUE NOT NULL,
                max_members INTEGER NOT NULL DEFAULT 5,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (owner_id) REFERENCES users (user_id)
            );

            CREATE TABLE IF NOT EXISTS family_members (
                owner_id INTEGER NOT NULL,
                member_id INTEGER NOT NULL UNIQUE,
                joined_at INTEGER NOT NULL,
                PRIMARY KEY (owner_id, member_id),
                FOREIGN KEY (owner_id) REFERENCES family_groups (owner_id),
                FOREIGN KEY (member_id) REFERENCES users (user_id)
            );

            CREATE TABLE IF NOT EXISTS team_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                details TEXT NOT NULL,
                created_at INTEGER NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            );
            """
        )
        # Safe column migrations for existing databases
        cursor = await self.conn.execute("PRAGMA table_info(users)")
        cols = {row["name"] for row in await cursor.fetchall()}
        for col in ("notified_3d_for", "notified_1d_for", "notified_expired_for"):
            if col not in cols:
                await self.conn.execute(
                    f"ALTER TABLE users ADD COLUMN {col} INTEGER NOT NULL DEFAULT 0"
                )
        if "preferred_country" not in cols:
            await self.conn.execute(
                "ALTER TABLE users ADD COLUMN preferred_country TEXT NOT NULL DEFAULT 'NL'"
            )
        if "subscription_tier" not in cols:
            await self.conn.execute(
                "ALTER TABLE users ADD COLUMN subscription_tier TEXT NOT NULL DEFAULT 'plus'"
            )
        await self.conn.commit()

    @staticmethod
    def _row_to_user(row: aiosqlite.Row) -> UserRecord:
        return UserRecord(
            user_id=row["user_id"],
            username=row["username"],
            full_name=row["full_name"],
            referrer_id=row["referrer_id"],
            referral_bonus_paid=bool(row["referral_bonus_paid"]),
            trial_used=bool(row["trial_used"]),
            balance_rub=row["balance_rub"],
            bonus_days_earned=row["bonus_days_earned"],
            vpn_uuid=row["vpn_uuid"],
            vpn_sub_id=row["vpn_sub_id"],
            vpn_sub_url=row["vpn_sub_url"],
            expires_at=row["expires_at"],
            created_at=row["created_at"],
            preferred_country=row["preferred_country"] if "preferred_country" in row.keys() else "NL",
            subscription_tier=row["subscription_tier"] if "subscription_tier" in row.keys() else "plus",
        )

    async def get_user(self, user_id: int) -> UserRecord | None:
        cursor = await self.conn.execute(
            "SELECT * FROM users WHERE user_id = ?", (user_id,)
        )
        row = await cursor.fetchone()
        return self._row_to_user(row) if row else None

    async def upsert_user(
        self,
        user_id: int,
        username: str | None,
        full_name: str,
        referrer_id: int | None = None,
    ) -> tuple[UserRecord, bool]:
        existing = await self.get_user(user_id)
        if existing is not None:
            await self.conn.execute(
                "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
                (username, full_name, user_id),
            )
            await self.conn.commit()
            updated = await self.get_user(user_id)
            assert updated is not None
            return updated, False

        # Prevent self-referral and ensure referrer exists
        valid_referrer: int | None = None
        if referrer_id and referrer_id != user_id:
            ref_user = await self.get_user(referrer_id)
            if ref_user is not None:
                valid_referrer = referrer_id

        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, full_name, referrer_id, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (user_id, username, full_name, valid_referrer, utcnow_ts()),
        )
        await self.conn.commit()
        created = await self.get_user(user_id)
        assert created is not None
        return created, True

    async def update_subscription(
        self,
        user_id: int,
        vpn_uuid: str,
        vpn_sub_id: str,
        vpn_sub_url: str,
        expires_at: int,
        mark_trial_used: bool = False,
    ) -> UserRecord:
        if mark_trial_used:
            await self.conn.execute(
                """
                UPDATE users
                SET vpn_uuid = ?, vpn_sub_id = ?, vpn_sub_url = ?, expires_at = ?, trial_used = 1
                WHERE user_id = ?
                """,
                (vpn_uuid, vpn_sub_id, vpn_sub_url, expires_at, user_id),
            )
        else:
            await self.conn.execute(
                """
                UPDATE users
                SET vpn_uuid = ?, vpn_sub_id = ?, vpn_sub_url = ?, expires_at = ?
                WHERE user_id = ?
                """,
                (vpn_uuid, vpn_sub_id, vpn_sub_url, expires_at, user_id),
            )
        await self.conn.commit()
        user = await self.get_user(user_id)
        assert user is not None
        return user

    async def mark_referral_bonus_paid(
        self,
        referred_id: int,
        referrer_id: int,
        bonus_days: int,
    ) -> None:
        await self.conn.execute(
            "UPDATE users SET referral_bonus_paid = 1 WHERE user_id = ?",
            (referred_id,),
        )
        await self.conn.execute(
            "UPDATE users SET bonus_days_earned = bonus_days_earned + ? WHERE user_id = ?",
            (bonus_days, referrer_id),
        )
        await self.conn.execute(
            """
            INSERT INTO referral_events (referrer_id, referred_id, event_type, bonus_days, bonus_rub, created_at)
            VALUES (?, ?, 'invite_days', ?, 0, ?)
            """,
            (referrer_id, referred_id, bonus_days, utcnow_ts()),
        )
        await self.conn.commit()

    async def add_referral_commission(
        self,
        referrer_id: int,
        referred_id: int,
        amount_rub: int,
    ) -> None:
        await self.conn.execute(
            "UPDATE users SET balance_rub = balance_rub + ? WHERE user_id = ?",
            (amount_rub, referrer_id),
        )
        await self.conn.execute(
            """
            INSERT INTO referral_events (referrer_id, referred_id, event_type, bonus_days, bonus_rub, created_at)
            VALUES (?, ?, 'payment_commission', 0, ?, ?)
            """,
            (referrer_id, referred_id, amount_rub, utcnow_ts()),
        )
        await self.conn.commit()

    async def deduct_balance(self, user_id: int, amount_rub: int) -> bool:
        cursor = await self.conn.execute(
            """
            UPDATE users
            SET balance_rub = balance_rub - ?
            WHERE user_id = ? AND balance_rub >= ?
            """,
            (amount_rub, user_id, amount_rub),
        )
        await self.conn.commit()
        return cursor.rowcount > 0

    async def get_referral_stats(self, user_id: int) -> dict[str, int]:
        cur1 = await self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE referrer_id = ?", (user_id,)
        )
        invited = (await cur1.fetchone())["cnt"]

        cur2 = await self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE referrer_id = ? AND referral_bonus_paid = 1",
            (user_id,),
        )
        activated = (await cur2.fetchone())["cnt"]

        cur3 = await self.conn.execute(
            "SELECT COALESCE(SUM(bonus_rub), 0) AS total FROM referral_events WHERE referrer_id = ?",
            (user_id,),
        )
        total_earned_rub = (await cur3.fetchone())["total"]

        user = await self.get_user(user_id)
        return {
            "invited": invited,
            "activated": activated,
            "bonus_days": user.bonus_days_earned if user else 0,
            "balance_rub": user.balance_rub if user else 0,
            "total_earned_rub": total_earned_rub,
        }

    async def create_payment(
        self,
        user_id: int,
        provider: str,
        external_id: str,
        plan_code: str,
        amount_rub: int,
        status: str = "pending",
    ) -> int:
        paid_at = utcnow_ts() if status == "paid" else None
        cursor = await self.conn.execute(
            """
            INSERT INTO payments (user_id, provider, external_id, plan_code, amount_rub, status, created_at, paid_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (user_id, provider, external_id, plan_code, amount_rub, status, utcnow_ts(), paid_at),
        )
        await self.conn.commit()
        return int(cursor.lastrowid)

    # --- Subscription tier & SVOBODA FAMILY ---
    async def set_subscription_tier(self, user_id: int, tier: str) -> None:
        await self.conn.execute(
            "UPDATE users SET subscription_tier = ? WHERE user_id = ?",
            (tier, user_id),
        )
        await self.conn.commit()

    async def ensure_family_group(self, owner_id: int, max_members: int = 5) -> dict[str, Any]:
        import secrets as _secrets

        cursor = await self.conn.execute(
            "SELECT * FROM family_groups WHERE owner_id = ?", (owner_id,)
        )
        row = await cursor.fetchone()
        if row:
            return dict(row)

        token = _secrets.token_hex(6)
        await self.conn.execute(
            """
            INSERT INTO family_groups (owner_id, invite_token, max_members, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (owner_id, token, max_members, utcnow_ts()),
        )
        await self.conn.commit()
        cursor = await self.conn.execute(
            "SELECT * FROM family_groups WHERE owner_id = ?", (owner_id,)
        )
        return dict(await cursor.fetchone())

    async def rotate_family_token(self, owner_id: int) -> str:
        import secrets as _secrets

        token = _secrets.token_hex(6)
        await self.ensure_family_group(owner_id)
        await self.conn.execute(
            "UPDATE family_groups SET invite_token = ? WHERE owner_id = ?",
            (token, owner_id),
        )
        await self.conn.commit()
        return token

    async def get_family_group_by_token(self, token: str) -> dict[str, Any] | None:
        cursor = await self.conn.execute(
            "SELECT * FROM family_groups WHERE invite_token = ?", (token.strip(),)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_family_members(self, owner_id: int) -> list[UserRecord]:
        cursor = await self.conn.execute(
            """
            SELECT u.* FROM family_members fm
            JOIN users u ON u.user_id = fm.member_id
            WHERE fm.owner_id = ?
            ORDER BY fm.joined_at ASC
            """,
            (owner_id,),
        )
        return [self._row_to_user(row) for row in await cursor.fetchall()]

    async def get_user_family_owner(self, member_id: int) -> int | None:
        cursor = await self.conn.execute(
            "SELECT owner_id FROM family_members WHERE member_id = ?", (member_id,)
        )
        row = await cursor.fetchone()
        return int(row["owner_id"]) if row else None

    async def add_family_member(self, owner_id: int, member_id: int) -> None:
        if owner_id == member_id:
            raise ValueError("Ты уже владелец этой семейной группы.")
        existing_owner = await self.get_user_family_owner(member_id)
        if existing_owner is not None:
            if existing_owner == owner_id:
                raise ValueError("Ты уже состоишь в этой семейной группе.")
            raise ValueError("Ты уже подключён к другой семейной группе SVOBODA FAMILY.")

        group = await self.ensure_family_group(owner_id)
        members = await self.get_family_members(owner_id)
        # max_members includes owner -> max invited = max_members - 1
        if len(members) >= int(group["max_members"]) - 1:
            raise ValueError("Все свободные места в этой группе SVOBODA FAMILY уже заняты.")

        await self.conn.execute(
            "INSERT INTO family_members (owner_id, member_id, joined_at) VALUES (?, ?, ?)",
            (owner_id, member_id, utcnow_ts()),
        )
        await self.conn.commit()

    async def remove_family_member(self, owner_id: int, member_id: int) -> bool:
        cursor = await self.conn.execute(
            "DELETE FROM family_members WHERE owner_id = ? AND member_id = ?",
            (owner_id, member_id),
        )
        await self.conn.commit()
        return cursor.rowcount > 0

    # --- SVOBODA TEAM leads ---
    async def create_team_request(self, user_id: int, details: str) -> int:
        cursor = await self.conn.execute(
            "INSERT INTO team_requests (user_id, details, created_at) VALUES (?, ?, ?)",
            (user_id, details.strip(), utcnow_ts()),
        )
        await self.conn.commit()
        return int(cursor.lastrowid)

    async def get_payment_by_external_id(self, external_id: str) -> dict[str, Any] | None:
        cursor = await self.conn.execute(
            "SELECT * FROM payments WHERE external_id = ?", (external_id,)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def mark_payment_paid(self, external_id: str) -> bool:
        cursor = await self.conn.execute(
            """
            UPDATE payments
            SET status = 'paid', paid_at = ?
            WHERE external_id = ? AND status != 'paid'
            """,
            (utcnow_ts(), external_id),
        )
        await self.conn.commit()
        return cursor.rowcount > 0

    async def get_all_user_ids(self) -> list[int]:
        cursor = await self.conn.execute("SELECT user_id FROM users")
        rows = await cursor.fetchall()
        return [row["user_id"] for row in rows]

    async def get_admin_stats(self) -> dict[str, int]:
        now = utcnow_ts()
        total_users = (await (await self.conn.execute("SELECT COUNT(*) FROM users")).fetchone())[0]
        active_subs = (
            await (
                await self.conn.execute(
                    "SELECT COUNT(*) FROM users WHERE expires_at > ?", (now,)
                )
            ).fetchone()
        )[0]
        paid_count = (
            await (
                await self.conn.execute(
                    "SELECT COUNT(*) FROM payments WHERE status = 'paid'"
                )
            ).fetchone()
        )[0]
        revenue_rub = (
            await (
                await self.conn.execute(
                    "SELECT COALESCE(SUM(amount_rub), 0) FROM payments WHERE status = 'paid'"
                )
            ).fetchone()
        )[0]
        return {
            "total_users": total_users,
            "active_subs": active_subs,
            "paid_count": paid_count,
            "revenue_rub": revenue_rub,
        }

    # --- Pending payments (for background auto-check) ---
    async def get_pending_payments(self, max_age_seconds: int = 7200) -> list[dict[str, Any]]:
        cutoff = utcnow_ts() - max_age_seconds
        cursor = await self.conn.execute(
            """
            SELECT * FROM payments
            WHERE status = 'pending'
              AND provider IN ('cryptobot', 'filestorager')
              AND created_at >= ?
            ORDER BY created_at ASC
            """,
            (cutoff,),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]

    # --- Subscription expiry reminders ---
    async def get_expiry_reminders(self, now_ts: int | None = None) -> list[tuple[UserRecord, str]]:
        now = now_ts if now_ts is not None else utcnow_ts()
        day = 86_400
        results: list[tuple[UserRecord, str]] = []

        # 3 days left (between 24h and 72h remaining)
        cur_3d = await self.conn.execute(
            """
            SELECT * FROM users
            WHERE vpn_sub_url IS NOT NULL
              AND expires_at > ? AND expires_at <= ?
              AND notified_3d_for != expires_at
            """,
            (now + day, now + 3 * day),
        )
        for row in await cur_3d.fetchall():
            results.append((self._row_to_user(row), "3d"))

        # 1 day left (between 0 and 24h remaining)
        cur_1d = await self.conn.execute(
            """
            SELECT * FROM users
            WHERE vpn_sub_url IS NOT NULL
              AND expires_at > ? AND expires_at <= ?
              AND notified_1d_for != expires_at
            """,
            (now, now + day),
        )
        for row in await cur_1d.fetchall():
            results.append((self._row_to_user(row), "1d"))

        # Recently expired (within last 7 days)
        cur_exp = await self.conn.execute(
            """
            SELECT * FROM users
            WHERE vpn_sub_url IS NOT NULL
              AND expires_at > 0
              AND expires_at <= ? AND expires_at >= ?
              AND notified_expired_for != expires_at
            """,
            (now, now - 7 * day),
        )
        for row in await cur_exp.fetchall():
            results.append((self._row_to_user(row), "expired"))

        return results

    async def mark_expiry_notified(self, user_id: int, kind: str, expires_at: int) -> None:
        col_map = {
            "3d": "notified_3d_for",
            "1d": "notified_1d_for",
            "expired": "notified_expired_for",
        }
        col = col_map.get(kind)
        if not col:
            return
        await self.conn.execute(
            f"UPDATE users SET {col} = ? WHERE user_id = ?",
            (expires_at, user_id),
        )
        await self.conn.commit()

    # --- Promo codes ---
    async def create_promo_code(self, code: str, bonus_days: int, max_uses: int = 1) -> None:
        normalized = code.strip().upper()
        await self.conn.execute(
            """
            INSERT INTO promo_codes (code, bonus_days, max_uses, used_count, is_active, created_at)
            VALUES (?, ?, ?, 0, 1, ?)
            ON CONFLICT(code) DO UPDATE SET
                bonus_days = excluded.bonus_days,
                max_uses = excluded.max_uses,
                is_active = 1
            """,
            (normalized, bonus_days, max_uses, utcnow_ts()),
        )
        await self.conn.commit()

    async def list_promo_codes(self) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            "SELECT * FROM promo_codes WHERE is_active = 1 ORDER BY created_at DESC LIMIT 20"
        )
        return [dict(row) for row in await cursor.fetchall()]

    async def redeem_promo_code(self, code: str, user_id: int) -> int:
        normalized = code.strip().upper()
        cursor = await self.conn.execute(
            "SELECT * FROM promo_codes WHERE code = ? AND is_active = 1",
            (normalized,),
        )
        promo = await cursor.fetchone()
        if not promo:
            raise ValueError("Промокод не найден или уже неактивен.")

        if promo["max_uses"] > 0 and promo["used_count"] >= promo["max_uses"]:
            raise ValueError("Лимит активаций этого промокода исчерпан.")

        dup = await self.conn.execute(
            "SELECT 1 FROM promo_redemptions WHERE code = ? AND user_id = ?",
            (normalized, user_id),
        )
        if await dup.fetchone():
            raise ValueError("Вы уже активировали этот промокод.")

        await self.conn.execute(
            "INSERT INTO promo_redemptions (code, user_id, redeemed_at) VALUES (?, ?, ?)",
            (normalized, user_id, utcnow_ts()),
        )
        await self.conn.execute(
            "UPDATE promo_codes SET used_count = used_count + 1 WHERE code = ?",
            (normalized,),
        )
        await self.conn.commit()
        return int(promo["bonus_days"])

    # --- Preferred country ---
    async def set_preferred_country(self, user_id: int, country_code: str) -> None:
        await self.conn.execute(
            "UPDATE users SET preferred_country = ? WHERE user_id = ?",
            (country_code.upper(), user_id),
        )
        await self.conn.commit()

    # --- History & Withdrawals ---
    async def get_user_payments(self, user_id: int, limit: int = 10) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            """
            SELECT * FROM payments
            WHERE user_id = ? AND status = 'paid'
            ORDER BY COALESCE(paid_at, created_at) DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        return [dict(row) for row in await cursor.fetchall()]

    async def get_user_referral_events(self, user_id: int, limit: int = 10) -> list[dict[str, Any]]:
        cursor = await self.conn.execute(
            """
            SELECT * FROM referral_events
            WHERE referrer_id = ?
            ORDER BY created_at DESC
            LIMIT ?
            """,
            (user_id, limit),
        )
        return [dict(row) for row in await cursor.fetchall()]

    async def create_withdrawal(
        self,
        user_id: int,
        amount_rub: int,
        payout_details: str,
        min_amount: int = 1000,
    ) -> int:
        if amount_rub < min_amount:
            raise ValueError(f"Минимальная сумма вывода — {min_amount} ₽.")
        ok = await self.deduct_balance(user_id, amount_rub)
        if not ok:
            raise ValueError("Недостаточно средств на балансе SVOBODA FRIENDS.")
        cursor = await self.conn.execute(
            """
            INSERT INTO withdrawals (user_id, amount_rub, payout_details, status, created_at)
            VALUES (?, ?, ?, 'pending', ?)
            """,
            (user_id, amount_rub, payout_details.strip(), utcnow_ts()),
        )
        await self.conn.commit()
        return int(cursor.lastrowid)

    # --- Subscription tier & SVOBODA FAMILY ---
    async def set_subscription_tier(self, user_id: int, tier: str) -> None:
        await self.conn.execute(
            "UPDATE users SET subscription_tier = ? WHERE user_id = ?",
            (tier, user_id),
        )
        await self.conn.commit()

    async def ensure_family_group(self, owner_id: int, max_members: int = 5) -> dict[str, Any]:
        import secrets as _secrets

        cursor = await self.conn.execute(
            "SELECT * FROM family_groups WHERE owner_id = ?", (owner_id,)
        )
        row = await cursor.fetchone()
        if row:
            return dict(row)

        token = _secrets.token_hex(6)
        await self.conn.execute(
            """
            INSERT INTO family_groups (owner_id, invite_token, max_members, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (owner_id, token, max_members, utcnow_ts()),
        )
        await self.conn.commit()
        cursor = await self.conn.execute(
            "SELECT * FROM family_groups WHERE owner_id = ?", (owner_id,)
        )
        return dict(await cursor.fetchone())

    async def rotate_family_token(self, owner_id: int) -> str:
        import secrets as _secrets

        token = _secrets.token_hex(6)
        await self.ensure_family_group(owner_id)
        await self.conn.execute(
            "UPDATE family_groups SET invite_token = ? WHERE owner_id = ?",
            (token, owner_id),
        )
        await self.conn.commit()
        return token

    async def get_family_group_by_token(self, token: str) -> dict[str, Any] | None:
        cursor = await self.conn.execute(
            "SELECT * FROM family_groups WHERE invite_token = ?", (token.strip(),)
        )
        row = await cursor.fetchone()
        return dict(row) if row else None

    async def get_family_members(self, owner_id: int) -> list[UserRecord]:
        cursor = await self.conn.execute(
            """
            SELECT u.* FROM family_members fm
            JOIN users u ON u.user_id = fm.member_id
            WHERE fm.owner_id = ?
            ORDER BY fm.joined_at ASC
            """,
            (owner_id,),
        )
        return [self._row_to_user(row) for row in await cursor.fetchall()]

    async def get_user_family_owner(self, member_id: int) -> int | None:
        cursor = await self.conn.execute(
            "SELECT owner_id FROM family_members WHERE member_id = ?", (member_id,)
        )
        row = await cursor.fetchone()
        return int(row["owner_id"]) if row else None

    async def add_family_member(self, owner_id: int, member_id: int) -> None:
        if owner_id == member_id:
            raise ValueError("Ты уже владелец этой семейной группы.")
        existing_owner = await self.get_user_family_owner(member_id)
        if existing_owner is not None:
            if existing_owner == owner_id:
                raise ValueError("Ты уже состоишь в этой семейной группе.")
            raise ValueError("Ты уже подключён к другой семейной группе SVOBODA FAMILY.")

        group = await self.ensure_family_group(owner_id)
        members = await self.get_family_members(owner_id)
        # max_members includes owner -> max invited = max_members - 1
        if len(members) >= int(group["max_members"]) - 1:
            raise ValueError("Все свободные места в этой группе SVOBODA FAMILY уже заняты.")

        await self.conn.execute(
            "INSERT INTO family_members (owner_id, member_id, joined_at) VALUES (?, ?, ?)",
            (owner_id, member_id, utcnow_ts()),
        )
        await self.conn.commit()

    async def remove_family_member(self, owner_id: int, member_id: int) -> bool:
        cursor = await self.conn.execute(
            "DELETE FROM family_members WHERE owner_id = ? AND member_id = ?",
            (owner_id, member_id),
        )
        await self.conn.commit()
        return cursor.rowcount > 0

    # --- SVOBODA TEAM leads ---
    async def create_team_request(self, user_id: int, details: str) -> int:
        cursor = await self.conn.execute(
            "INSERT INTO team_requests (user_id, details, created_at) VALUES (?, ?, ?)",
            (user_id, details.strip(), utcnow_ts()),
        )
        await self.conn.commit()
        return int(cursor.lastrowid)
