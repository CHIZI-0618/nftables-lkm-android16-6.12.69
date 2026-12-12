#!/system/bin/sh
# Loads packaged nftables modules during Magisk's late_start service phase.

MODID=nftables-android16-6.12
case "$0" in
  */*) MODDIR=${0%/*} ;;
  *) MODDIR="/data/adb/modules/$MODID" ;;
esac
LOG="/data/local/tmp/$MODID.log"
MARK="/data/adb/$MODID/.loaded"
BOOT_ID=$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)

mkdir -p "/data/adb/$MODID" 2>/dev/null

log() {
  echo "[$(date '+%H:%M:%S')] $*" >> "$LOG" 2>/dev/null
}

if [ -n "$BOOT_ID" ] && [ -f "$MARK" ] && [ "$(cat "$MARK" 2>/dev/null)" = "$BOOT_ID" ]; then
  log "already loaded this boot"
  exit 0
fi

: > "$LOG"
log "${NFTABLES_LOAD_REASON:-service.sh} start, running release: $(uname -r)"

if [ "$(cat /proc/sys/kernel/modules_disabled 2>/dev/null || echo 0)" = "1" ]; then
  log "ERROR: modules_disabled=1, cannot load"
  exit 0
fi

if [ -s "$MODDIR/modules/modules.order" ]; then
  KODIR="$MODDIR/modules"
elif [ -s "/data/local/tmp/$MODID/modules/modules.order" ]; then
  KODIR="/data/local/tmp/$MODID/modules"
else
  log "ERROR: no modules directory in $MODDIR/modules or /data/local/tmp/$MODID/modules"
  exit 0
fi

ORDERFILE="$KODIR/modules.order"
DEPFILE="$KODIR/modules.dep"
if [ ! -s "$ORDERFILE" ] || [ ! -s "$DEPFILE" ]; then
  log "ERROR: modules.order or modules.dep missing from $KODIR"
  exit 0
fi

module_loaded() {
  _name=$(basename "${1%.ko}" | tr '-' '_')
  [ -d "/sys/module/$_name" ]
}

deps_loaded() {
  _module="$1"
  _line=$(grep -F -m 1 "$_module.ko:" "$DEPFILE" 2>/dev/null)
  [ -n "$_line" ] || {
    log "ERROR: $_module has no entry in modules.dep"
    return 1
  }

  _deps=${_line#*:}
  for _dep in $_deps; do
    if ! module_loaded "$_dep"; then
      log "ERROR: $_module dependency not loaded: $_dep"
      return 1
    fi
  done
  return 0
}

fail=0
total=0
loaded=0
skipped=0
while IFS= read -r module_file || [ -n "$module_file" ]; do
  [ -n "$module_file" ] || continue
  module=${module_file##*/}
  module=${module%.ko}
  total=$((total + 1))
  ko="$KODIR/$module.ko"

  if [ ! -s "$ko" ]; then
    log "ERROR: missing or empty module: $ko"
    fail=1
    continue
  fi
  if module_loaded "$module"; then
    log "skip $module (already loaded)"
    skipped=$((skipped + 1))
    continue
  fi
  if ! deps_loaded "$module"; then
    fail=1
    continue
  fi
  if insmod "$ko" 2>>"$LOG"; then
    log "loaded $module"
    loaded=$((loaded + 1))
  else
    log "ERROR: insmod $module failed (see dmesg; not force-loaded)"
    fail=1
  fi
done < "$ORDERFILE"

if [ "$total" -eq 0 ]; then
  log "ERROR: modules.order is empty"
  fail=1
fi

if [ "$fail" -eq 0 ]; then
  if [ -n "$BOOT_ID" ]; then
    printf '%s\n' "$BOOT_ID" > "$MARK" 2>/dev/null
  fi
  log "all $total modules available from $KODIR ($loaded loaded, $skipped already loaded)"
else
  log "one or more modules failed; check dmesg and $LOG"
fi

# Never block the Android boot sequence on module loading.
exit 0
