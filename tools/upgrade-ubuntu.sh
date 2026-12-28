#!/usr/bin/env bash
# Run after a fast-forward pull, from the checkout used by pharmora.service.
set -euo pipefail
cd "$(dirname "$0")/.."
db=/var/lib/pharmora/pharmavision.sqlite3
if [[ ! -f "$db" || ! -s "$db" ]]; then
  echo "Không tìm thấy database đang dùng tại $db. Dừng cập nhật." >&2
  exit 1
fi
systemctl is-active --quiet pharmora || { echo 'Dịch vụ pharmora chưa chạy.' >&2; exit 1; }
config=$(systemctl show pharmora -p Environment --value)
[[ " $config " == *" PHARMAVISION_DB=$db "* ]] || { echo 'Cấu hình database khác mặc định. Dừng cập nhật.' >&2; exit 1; }
[[ $(systemctl show pharmora -p WorkingDirectory --value) == "$(pwd -P)" ]] || { echo 'Sai thư mục dịch vụ.' >&2; exit 1; }
python3 tools/build_assets.py --check
env -u PHARMAVISION_DB -u PHARMAVISION_SECURE_COOKIE python3 -m unittest -q test_app.py
# Freeze writes until the pre-migration snapshot is verified.
systemctl stop pharmora
trap 'echo "Dịch vụ đã dừng. Kiểm tra bản sao và journalctl -u pharmora trước khi khởi động lại." >&2' ERR
backup=$(python3 tools/backup.py --db "$db")
echo "Đã kiểm tra bản sao $backup"
systemctl start pharmora
trap - ERR
curl -fsS --retry 8 --retry-delay 1 --retry-connrefused --max-time 5 http://127.0.0.1:8080/api/health
printf '\n'
systemctl is-active pharmora
if ! runuser -u pharmora -- tesseract --list-langs; then
  echo 'OCR chưa sẵn sàng. Xem hướng dẫn Ubuntu trong README.' >&2
fi
