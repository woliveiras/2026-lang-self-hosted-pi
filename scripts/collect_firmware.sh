#!/usr/bin/env bash
# collect_firmware.sh
#
# Capture firmware/bootloader/PMIC versioning on a Raspberry Pi 5
# for inclusion in the paper hardware table (Table 2).
#
# Run on the Pi (not on the workstation):
#   bash scripts/collect_firmware.sh > data/firmware_info.txt
#
# Then commit data/firmware_info.txt and copy the relevant values
# into paper.tex Table tab:hardware.

set -u

section() { printf '\n=== %s ===\n' "$1"; }

section "Pi model"
cat /sys/firmware/devicetree/base/model 2>/dev/null | tr -d '\0'
printf '\n'

section "Kernel"
uname -srvmo

section "OS release"
. /etc/os-release 2>/dev/null && printf '%s %s (%s)\n' "${NAME:-?}" "${VERSION:-?}" "${VERSION_CODENAME:-?}"

section "Firmware (vcgencmd version)"
vcgencmd version

section "Bootloader version"
vcgencmd bootloader_version

section "Bootloader config (commit / capability summary)"
# Capture just the metadata lines, not the full config dump.
vcgencmd bootloader_config 2>/dev/null | grep -E '^(BOOT_ORDER|PSU_MAX_CURRENT|POWER_OFF_ON_HALT|BOOT_UART|WAKE_ON_GPIO|ENABLE_SELF_UPDATE)=' || true

section "EEPROM update channel"
sudo -n rpi-eeprom-config 2>/dev/null | head -20 || \
  echo "(rpi-eeprom-config not available without sudo; skip if not critical)"

section "PMIC ADC snapshot (one sample)"
vcgencmd pmic_read_adc 2>/dev/null | head -20

section "Throttle bits at capture time"
vcgencmd get_throttled

section "CPU info (first core stanza)"
head -27 /proc/cpuinfo

section "Memory total"
grep MemTotal /proc/meminfo

section "Capture timestamp"
date -Is
