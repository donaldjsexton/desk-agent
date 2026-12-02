#!/bin/bash
# Nightly pull of prod backups (zip: pg dump+.env+private) and public uploads to this machine.
S="ssh -i /home/agent/.ssh/id_ed25519_agent -o BatchMode=yes"
H=deploy@prod
D=/home/agent/backups/dsp
mkdir -p $D/zips $D/public
rsync -as -e "$S" "$H:/srv/dsp/shared/backups/Donald Sexton Photography/" $D/zips/ 2>&1 | tail -3; r1=${PIPESTATUS[0]}
rsync -a -e "$S" $H:/srv/dsp/shared/storage/app/public/ $D/public/ 2>&1 | tail -3; r2=${PIPESTATUS[0]}
find $D/zips -type f -mtime +30 -delete
echo "$(date -Is) backup pull $([ "$r1" = 0 ] && [ "$r2" = 0 ] && echo done || echo "FAILED zips=$r1 public=$r2")" >> $D/pull.log
