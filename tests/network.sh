#!/usr/bin/env bash
# No root, network, package installation or real sysctl changes.
set -eu
cd "$(dirname "$0")/.."
source ./vk.sh
tmpdir=$(mktemp -d)
trap 'rm -rf -- "$tmpdir"' EXIT
NET_STATE="$tmpdir/state"
NET_DROP="$tmpdir/drop.conf"
VK_FWD="$tmpdir/forwards"
cc_value=cubic
q_value=fq_codel
confirm(){ return 0; }
clear(){ :; }
sysctl(){
  case "$*" in
    "-n $NET_CC") echo "$cc_value" ;;
    "-n $NET_Q") echo "$q_value" ;;
    "-n net.ipv4.tcp_available_congestion_control") echo "cubic bbr" ;;
    "-q -w $NET_Q="*) q_value=${3#*=} ;;
    "-q -w $NET_CC="*)
      [[ "$3" != "$NET_CC=bbr" || ${fail_cc:-0} == 0 ]] || return 1
      cc_value=${3#*=} ;;
    *) return 1 ;;
  esac
}
net_port 65535
! net_port 65536 || exit 1
! net_port 08 || exit 1
net_host example.org
! net_host '-bad' || exit 1
! net_host 'host/port' || exit 1
net_tune trial
[[ "$(net_values)" == "bbr fq" && ! -e "$NET_DROP" ]]
net_tune save
net_tune save
[[ "$(cat "$NET_STATE/original")" == "cubic fq_codel" ]]
net_file | cmp - "$NET_DROP"
net_tune undo
[[ "$(net_values)" == "cubic fq_codel" && ! -e "$NET_DROP" ]]
echo manual > "$NET_DROP"
if net_tune save; then exit 1; fi
[[ "$(cat "$NET_DROP")" == manual ]]
rm "$NET_DROP"
fail_cc=1
if net_tune save; then exit 1; fi
[[ "$(net_values)" == "cubic fq_codel" && ! -e "$NET_DROP" && ! -e "$NET_STATE/original" ]]
fail_cc=0

net_tools(){ :; }
port_in_use(){ [[ "$1" == 5201 ]]; }
if net_server <<< 5201; then exit 1; fi
timeout(){
  case "$*" in
    "25 iperf3 "*)
      echo "$*" >> "$tmpdir/args"
      echo "{\"end\":{\"sum_received\":{\"bits_per_second\":$rate},\"sum_sent\":{\"retransmits\":2}}}" ;;
    "5 bash "*) echo "$*" >> "$tmpdir/relay" ;;
    "45 mtr "*) echo "$*" >> "$tmpdir/relay" ;;
    *) return 1 ;;
  esac
}
systemctl(){ :; }
ss(){ echo 'LISTEN 0 128 0.0.0.0:4321 0.0.0.0:*'; }
ping(){ echo "$*" >> "$tmpdir/relay"; }
if net_result <<< '{"error":"connection refused"}'; then exit 1; fi
rate=10000000
net_speed <<< $'example.org\n\n1'
rate=30000000
net_speed <<< $'example.org\n\n2'
rate=15000000
net_speed <<< $'example.org\n\n1'
grep -q -- '-t 5 -R' "$tmpdir/args"
net_history > "$tmpdir/results"
grep -q '+50.0%' "$tmpdir/results"
[[ "$(grep -c '%' "$tmpdir/results")" == 1 ]]
echo '4321|example.org|1234' > "$VK_FWD"
net_relay <<< 1
grep -q 'example.org 1234' "$tmpdir/relay"
grep -q 'mtr .*example.org' "$tmpdir/relay"
menu_network <<< $'7\n\n0' > "$tmpdir/menu"
grep -q '+50.0%' "$tmpdir/menu"
(main_menu <<< $'14\n0\n0') > "$tmpdir/main"
grep -q '14. 网络调优' "$tmpdir/main"
grep -q '检测 Realm 中转质量' "$tmpdir/main"
echo PASS
