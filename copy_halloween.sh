#!/bin/bash
S="/mnt/ntfs/Halloween Photos"; D=$HOME/Pictures/halloween/raw; L=$HOME/desk/state/out/halloween_copy.log
: > $L; ok=0; bad=0
find "$S" -type f | sort | while read -r f; do
  n=$(basename "$f"); [ -s "$D/$n" ] && [ "$(stat -c%s "$f")" = "$(stat -c%s "$D/$n")" ] && continue
  if timeout 90 cp -- "$f" "$D/$n.part" 2>>$L && mv "$D/$n.part" "$D/$n"; then echo "OK $n" >> $L
  else echo "FAIL $n" >> $L; rm -f "$D/$n.part"; fi
done
echo DONE >> $L
