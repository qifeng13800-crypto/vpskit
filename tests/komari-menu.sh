#!/usr/bin/env bash
# No real services, agents or timers.
set -eu
cd "$(dirname "$0")/.."
source ./vk.sh
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
KM_DIR="$work/komari"
KM_TIMER_BASE="$work/vpskit-komari-backup"
VK_BIN="$work/vk"
mkdir -p "$KM_DIR/data"
touch "$KM_DIR/data/komari.db"
echo '#!/usr/bin/env bash' > "$VK_BIN"
chmod +x "$VK_BIN"
systemctl(){ echo "$*" >> "$work/calls"; }
clear(){ :; }
km_status(){ :; }
km_require_python(){ :; }
km_engine(){ echo "$*" >> "$work/engine"; }

menu_komari <<< $'0' > "$work/menu"
grep -q '10. 定时自动备份' "$work/menu"
menu_komari <<< $'6\nn\n' >/dev/null
[[ ! -e "$work/engine" ]]
menu_komari <<< $'6\ny\n' >/dev/null
menu_komari <<< $'8\nexample.org\n\n\ny\n' >/dev/null
menu_komari <<< $'9\n' >/dev/null
grep -qx 'backup' "$work/engine"
grep -q '^migrate example.org 22' "$work/engine"
grep -qx 'verify' "$work/engine"

if km_schedule <<< $'1\n24'; then exit 1; fi
[[ ! -e "$KM_TIMER_BASE.timer" ]]
km_schedule <<< $'1\n08\ny'
grep -Fqx 'OnCalendar=*-*-* 08:00:00' "$KM_TIMER_BASE.timer"
grep -Fqx "ExecStart=/bin/bash $VK_BIN --komari-daily" "$KM_TIMER_BASE.service"
km_schedule <<< 2
grep -qx 'disable --now vpskit-komari-backup.timer' "$work/calls"
echo "manual" > "$KM_TIMER_BASE.timer"
if km_schedule <<< $'1\n3\ny'; then exit 1; fi
grep -qx manual "$KM_TIMER_BASE.timer"
need_root(){ :; }
main --komari-daily
grep -qx daily "$work/engine"
echo PASS
