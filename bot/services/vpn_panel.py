from __future__ import annotations

import json
import secrets
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass

import httpx

from bot.config import Settings


@dataclass
class VPNClientInfo:
    vpn_uuid: str
    sub_id: str
    sub_url: str
    expires_at: int


class VPNPanel(ABC):
    @abstractmethod
    async def upsert_client(
        self,
        user_id: int,
        expires_at: int,
        existing_uuid: str | None = None,
        existing_sub_id: str | None = None,
    ) -> VPNClientInfo:
        """Create or update a client on the VPN panel and return subscription details."""

    async def close(self) -> None:
        return None


class MockVPNProvider(VPNPanel):
    """Demo provider that works without a real VPS so you can test the entire bot locally."""

    def __init__(self, settings: Settings) -> None:
        self.sub_base_url = settings.xui_sub_base_url.rstrip("/")

    async def upsert_client(
        self,
        user_id: int,
        expires_at: int,
        existing_uuid: str | None = None,
        existing_sub_id: str | None = None,
    ) -> VPNClientInfo:
        client_uuid = existing_uuid or str(uuid.uuid4())
        sub_id = existing_sub_id or secrets.token_hex(8)
        sub_url = f"{self.sub_base_url}/{sub_id}"
        return VPNClientInfo(
            vpn_uuid=client_uuid,
            sub_id=sub_id,
            sub_url=sub_url,
            expires_at=expires_at,
        )


class ThreeXUIProvider(VPNPanel):
    """Real 3X-UI REST API client (VLESS + XTLS-Reality)."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.xui_base_url.rstrip("/")
        self.username = settings.xui_username
        self.password = settings.xui_password
        self.inbound_id = settings.xui_inbound_id
        self.sub_base_url = settings.xui_sub_base_url.rstrip("/")
        self.limit_ip = settings.xui_limit_ip
        self.total_gb = settings.xui_total_gb
        self._client = httpx.AsyncClient(timeout=20.0, verify=True)
        self._logged_in = False

    async def close(self) -> None:
        await self._client.aclose()

    async def _login(self) -> None:
        resp = await self._client.post(
            f"{self.base_url}/login",
            data={"username": self.username, "password": self.password},
        )
        resp.raise_for_status()
        payload = resp.json()
        if not payload.get("success"):
            raise RuntimeError(f"3X-UI login failed: {payload.get('msg')}")
        self._logged_in = True

    async def _post_json(self, path: str, body: dict) -> dict:
        if not self._logged_in:
            await self._login()

        resp = await self._client.post(f"{self.base_url}{path}", json=body)
        if resp.status_code in (401, 403, 404):
            # Re-authenticate if session cookie expired
            await self._login()
            resp = await self._client.post(f"{self.base_url}{path}", json=body)

        resp.raise_for_status()
        data = resp.json()
        if not data.get("success"):
            raise RuntimeError(f"3X-UI API error on {path}: {data.get('msg')}")
        return data

    async def upsert_client(
        self,
        user_id: int,
        expires_at: int,
        existing_uuid: str | None = None,
        existing_sub_id: str | None = None,
    ) -> VPNClientInfo:
        client_uuid = existing_uuid or str(uuid.uuid4())
        sub_id = existing_sub_id or secrets.token_hex(8)
        email = f"tg_{user_id}"
        total_bytes = self.total_gb * (1024 ** 3) if self.total_gb > 0 else 0

        client_obj = {
            "id": client_uuid,
            "flow": "xtls-rprx-vision",
            "email": email,
            "limitIp": self.limit_ip,
            "totalGB": total_bytes,
            "expiryTime": expires_at * 1000,  # 3X-UI expects milliseconds
            "enable": True,
            "tgId": str(user_id),
            "subId": sub_id,
            "reset": 0,
        }

        payload = {
            "id": self.inbound_id,
            "settings": json.dumps({"clients": [client_obj]}),
        }

        if existing_uuid:
            await self._post_json(f"/panel/api/inbounds/updateClient/{client_uuid}", payload)
        else:
            await self._post_json("/panel/api/inbounds/addClient", payload)

        return VPNClientInfo(
            vpn_uuid=client_uuid,
            sub_id=sub_id,
            sub_url=f"{self.sub_base_url}/{sub_id}",
            expires_at=expires_at,
        )


def create_vpn_panel(settings: Settings) -> VPNPanel:
    if settings.vpn_demo_mode:
        return MockVPNProvider(settings)
    return ThreeXUIProvider(settings)
