# SVOBODA — Telegram VPN Bot (3X-UI + VLESS Reality)

Готовый Telegram-бот для личного и коммерческого VPN-сервиса с:
- **Триалом на 14 дней** (2 недели бесплатно, 1 раз на пользователя)
- **Двойной реферальной системой**: `+7 дней` к подписке за приглашённого друга + `20%` с каждой его оплаты на баланс
- **Оплатой**: `pay.file-storager.ru` (Карты РФ / СБП), **Telegram Stars**, **CryptoBot** и оплата с реферального баланса
- **Демо-режимом (`VPN_DEMO_MODE=true`)**: можно полностью протестировать бота на своём ПК **без покупки VPS**
- **Готовой интеграцией с `3X-UI`** (VLESS + XTLS-Reality + ссылки-подписки)

---

## 1. Быстрый локальный запуск (без VPS)

1. Создайте бота в Telegram через `@BotFather` → `/newbot` → скопируйте токен.
2. Узнайте свой Telegram ID через `@userinfobot`.
3. Скопируйте `.env.example` в `.env` и заполните:
   - `BOT_TOKEN`
   - `ADMIN_IDS`
   - `BRAND_NAME` (ваше название VPN)
4. Установите зависимости и запустите:
   ```powershell
   py -3.13 -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   python -m bot.main
   ```
5. Откройте своего бота в Telegram и нажмите `/start` — всё уже работает в демо-режиме!

---

## 2. Подключение реального VPS (когда купите сервер)

1. Подключитесь к серверу (Ubuntu 24.04) по SSH и запустите `scripts/setup_vps.sh`.
2. В веб-панели `3X-UI`:
   - Создайте Inbound: **Protocol = `vless`**, **Port = `443`**, **Security = `Reality`**, **Flow = `xtls-rprx-vision`**, **uTLS = `chrome`**.
   - В разделе **Xray Settings → Routing Rules** добавьте правило блокировки `bittorrent` (`protocol: ["bittorrent"]`, `outboundTag: "blocked"`).
   - Включите **Subscription** в настройках панели.
3. В `.env` поменяйте:
   - `VPN_DEMO_MODE=false`
   - `XUI_BASE_URL`, `XUI_USERNAME`, `XUI_PASSWORD`, `XUI_INBOUND_ID`, `XUI_SUB_BASE_URL`
4. Запустите бота на сервере 24/7:
   ```bash
   docker compose up -d --build
   ```

---

## 3. Подключение `pay.file-storager.ru`

Когда получите API-документацию и ключи из личного кабинета `pay.file-storager.ru`:
- Укажите `FILESTORAGER_SHOP_ID` и `FILESTORAGER_API_KEY` в `.env`.
- При необходимости поправьте пути/поля в `bot/services/payments.py` (`FileStoragerPayClient`).
