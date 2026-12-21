from __future__ import annotations

from dataclasses import dataclass

import httpx

from bot.config import Settings


@dataclass
class PaymentInvoice:
    provider: str
    external_id: str
    pay_url: str
    amount_rub: int


class CryptoBotClient:
    """Client for @CryptoBot Crypto Pay API (https://pay.crypt.bot/api)."""

    def __init__(self, settings: Settings) -> None:
        self.api_url = settings.cryptobot_api_url.rstrip("/")
        self.token = settings.cryptobot_token
        self._client = httpx.AsyncClient(
            timeout=20.0,
            headers={"Crypto-Pay-API-Token": self.token},
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def create_invoice(
        self,
        amount_rub: int,
        description: str,
        payload: str,
    ) -> PaymentInvoice:
        resp = await self._client.post(
            f"{self.api_url}/createInvoice",
            json={
                "currency_type": "fiat",
                "fiat": "RUB",
                "amount": str(amount_rub),
                "description": description,
                "payload": payload,
                "expires_in": 3600,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            raise RuntimeError(f"CryptoBot error: {data}")
        result = data["result"]
        return PaymentInvoice(
            provider="cryptobot",
            external_id=str(result["invoice_id"]),
            pay_url=result["bot_invoice_url"],
            amount_rub=amount_rub,
        )

    async def is_invoice_paid(self, invoice_id: str) -> bool:
        resp = await self._client.get(
            f"{self.api_url}/getInvoices",
            params={"invoice_ids": invoice_id},
        )
        resp.raise_for_status()
        data = resp.json()
        if not data.get("ok"):
            return False
        items = data.get("result", {}).get("items", [])
        if not items:
            return False
        return items[0].get("status") == "paid"


class FileStoragerPayClient:
    """
    Adapter for pay.file-storager.ru.

    Note: Public API documentation for pay.file-storager.ru is not indexed openly.
    Once you grab the exact endpoint paths & auth headers from your merchant dashboard,
    adjust `_create_path`, `_status_path`, and the JSON fields below.
    """

    def __init__(self, settings: Settings) -> None:
        self.api_url = settings.filestorager_api_url.rstrip("/")
        self.shop_id = settings.filestorager_shop_id
        self.api_key = settings.filestorager_api_key
        self._client = httpx.AsyncClient(
            timeout=20.0,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
            },
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def create_invoice(
        self,
        order_id: str,
        amount_rub: int,
        description: str,
    ) -> PaymentInvoice:
        resp = await self._client.post(
            f"{self.api_url}/api/v1/payments/create",
            json={
                "shop_id": self.shop_id,
                "order_id": order_id,
                "amount": amount_rub,
                "currency": "RUB",
                "description": description,
            },
        )
        resp.raise_for_status()
        data = resp.json()
        pay_url = data.get("pay_url") or data.get("url") or data.get("payment_url")
        ext_id = str(data.get("payment_id") or data.get("id") or order_id)
        if not pay_url:
            raise RuntimeError(f"Unexpected pay.file-storager.ru response: {data}")
        return PaymentInvoice(
            provider="filestorager",
            external_id=ext_id,
            pay_url=pay_url,
            amount_rub=amount_rub,
        )

    async def is_invoice_paid(self, external_id: str) -> bool:
        resp = await self._client.get(
            f"{self.api_url}/api/v1/payments/{external_id}",
            params={"shop_id": self.shop_id},
        )
        resp.raise_for_status()
        data = resp.json()
        status = str(data.get("status", "")).lower()
        return status in {"paid", "success", "succeeded", "completed"}
