#!/system/bin/sh
# Magisk / KernelSU / APatch hot-load installer.
# SKIPUNZIP=1 keeps the module out of /system; module files are kept under
# /data/local/tmp and a service.sh is installed for the next boot.
# This file is sourced by the installer: do not call exit.

SKIPUNZIP=1

_nft_hotload_main() {
  MODID=nftables-android16-6.12
  TMPBASE="/data/local/tmp/$MODID"
  KODIR="$TMPBASE/modules"
  LOG="/data/local/tmp/$MODID.log"
  MARK="/data/adb/$MODID/.loaded"

  ui_print "- Installing service metadata to $MODPATH (no /system mount)"
  unzip -oq "$ZIPFILE" module.prop service.sh -d "$MODPATH"
  chmod 0755 "$MODPATH/service.sh" 2>/dev/null || true

  ui_print "- Extracting nftables modules to $KODIR"
  rm -rf "$TMPBASE"
  mkdir -p "$TMPBASE"
  unzip -oq "$ZIPFILE" 'modules/*' -d "$TMPBASE"

  if [ "${BOOTMODE:-false}" != "true" ]; then
    ui_print "- Recovery mode detected; modules will load at late_start on next boot"
    return 0
  fi

  LIVE_REL=$(uname -r)
  ui_print "- Hot-loading on $LIVE_REL"
  case "$LIVE_REL" in
    6.12.*) ;;
    *)
      ui_print "! Expected a 6.12.* kernel; skipping hot-load (files kept in $KODIR)"
      return 0
      ;;
  esac

  NFTABLES_LOAD_REASON=hot-load sh "$MODPATH/service.sh"
  if [ -f "$MARK" ] && [ "$(cat "$MARK" 2>/dev/null)" = "$(cat /proc/sys/kernel/random/boot_id 2>/dev/null)" ]; then
    ui_print "- Hot-load succeeded; service.sh will load modules at late_start after reboot"
  else
    ui_print "! Hot-load had errors; inspect $LOG and dmesg (modules were not force-loaded)"
  fi
  return 0
}

_nft_hotload_main
unset -f _nft_hotload_main
