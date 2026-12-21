#!/usr/bin/env bash
set -euo pipefail

echo "=== 1. Обновление системы ==="
apt-get update && apt-get upgrade -y
apt-get install -y curl ufw git

echo "=== 2. Включение ускорения сети TCP BBR ==="
cat <<EOF > /etc/sysctl.d/99-bbr.conf
net.core.default_qdisc=fq
net.ipv4.tcp_congestion_control=bbr
EOF
sysctl --system

echo "=== 3. Базовый фаервол UFW ==="
ufw allow 22/tcp
ufw allow 443/tcp
ufw allow 80/tcp
ufw --force enable

echo "=== 4. Установка панели 3X-UI ==="
bash <(curl -Ls https://raw.githubusercontent.com/mhsanaei/3x-ui/master/install.sh)

echo "=== Готово! ==="
echo "Не забудьте открыть порт панели 3X-UI и порт подписок в UFW:"
echo "  ufw allow <ПОРТ_ПАНЕЛИ>/tcp"
echo "  ufw allow 2096/tcp"
