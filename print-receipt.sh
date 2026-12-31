#!/usr/bin/env bash
DL=$(xdg-user-dir DOWNLOAD)
RECEIPT=$(ls -1 "$DL"/receipt_*.txt 2>/dev/null | sort | tail -1)
if [ -z "$RECEIPT" ]; then
  notify-send "No receipt found" "No receipt_*.txt in $DL"
  exit 1
fi
{
  printf '\033@'
  cat "$RECEIPT"
  printf '\n\n\n\n\n'
  printf '\033d\003'
  printf '\035VA\000'
} > /dev/usb/lp0
if [ $? -eq 0 ]; then
  notify-send "Receipt printed" "Printed: $(basename "$RECEIPT")"
else
  notify-send "Print failed" "Could not print $RECEIPT"
  exit 1
fi
