#!/bin/bash
# Optional: log battery state every 5 s, fsync'd so the last line survives power loss.
# The last line before a "# boot" marker is the state when the unit died.
B=$(for d in /sys/class/power_supply/*; do [ "$(cat $d/type)" = Battery ] && echo $d && break; done)
A=$(for d in /sys/class/power_supply/*; do [ "$(cat $d/type)" = Mains ] && echo $d && break; done)
LOG=/var/log/battlog.csv
[ -s "$LOG" ] || echo "time,voltage_V,current_mA,capacity_pct,status,ac_online,load1" > "$LOG"
echo "# boot $(date -Is)" >> "$LOG"
while :; do
  v=$(awk '{printf "%.3f",$1/1e6}' $B/voltage_now 2>/dev/null)
  c=$(awk '{printf "%d",$1/1e3}' $B/current_now 2>/dev/null)
  echo "$(date +%F\ %T),$v,$c,$(cat $B/capacity 2>/dev/null),$(cat $B/status 2>/dev/null),$(cat $A/online 2>/dev/null),$(cut -d' ' -f1 /proc/loadavg)" >> "$LOG"
  sync "$LOG"
  sleep 5
done
