#!/bin/sh
# run_all.sh <lua dir> <ext dir> <out dir>: every script, both Lua versions, source and stripped.
L=$1; EXT=$2; OUT=$3; mkdir -p "$OUT"; cd "$(dirname "$0")"
for v in 5.2 5.3; do for m in strip src; do
  for s in flight recovr gpsqr gpsqr_master; do
    "$L/lua$v" compare.lua $s $m "$L/luac$v" "$EXT" > "$OUT/$s-$v-$m.txt" &
  done
  "$L/lua$v" compare.lua inav $m "$L/luac$v" "$EXT" 1 > "$OUT/inav_pilot-$v-$m.txt" &
  "$L/lua$v" compare.lua inav $m "$L/luac$v" "$EXT" 0 > "$OUT/inav_default-$v-$m.txt" &
  wait
done; done
