#!/bin/bash
RECEIPT=$(find ~/Downloads -maxdepth 1 -name "receipt_*.txt" -type f -printf "%T@ %p\n" 2>/dev/null | sort -n | tail -1 | cut -d' ' -f2-)
if [ -z "$RECEIPT" ]; then
    notify-send "No receipt found" "No receipt_*.txt file found in Downloads."
    exit 1
fi
# Add 12 blank lines after receipt for tear-off
{ cat "$RECEIPT"; printf '\n%.0s' {1..12}; } | lp -d ReceiptPrinter -o raw
if [ $? -eq 0 ]; then
    notify-send "Receipt printed" "Printed: $(basename "$RECEIPT")"
    # Uncomment the next line to delete the file after printing
    # rm "$RECEIPT"
else
    notify-send "Print failed" "Could not print $RECEIPT"
    exit 1
fi
