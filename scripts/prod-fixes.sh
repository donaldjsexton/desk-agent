#!/bin/bash
# RUN BY DONALD (touches production). Sets up: nightly pg_dump + Laravel log rotation on Hetzner.
# Usage: bash ~/desk/scripts/prod-fixes.sh
set -e
KEY=~/.ssh/id_ed25519_agent
ssh -i $KEY deploy@prod 'sudo -n bash -s' <<'REMOTE'
set -e
install -d -m 700 -o postgres -g postgres /var/backups/dsp-db
cat > /etc/cron.d/dsp-db-backup <<'C'
30 3 * * * postgres pg_dump -Fc donald_sexton > /var/backups/dsp-db/.tmp.dump && mv /var/backups/dsp-db/.tmp.dump /var/backups/dsp-db/dsp-$(date +\%F).dump && find /var/backups/dsp-db -name 'dsp-*.dump' -mtime +14 -delete
C
cat > /etc/logrotate.d/dsp-laravel <<'C'
/srv/dsp/shared/storage/logs/*.log {
    su deploy www-data
    daily
    rotate 14
    compress
    missingok
    notifempty
    copytruncate
}
C
sudo -u postgres pg_dump -Fc donald_sexton > /var/backups/dsp-db/dsp-first.dump
ls -la /var/backups/dsp-db
logrotate -d /etc/logrotate.d/dsp-laravel >/dev/null 2>&1 && echo "logrotate config ok"
REMOTE
echo "Done. Backups live ON the same server: also enable Hetzner snapshots or copy them offsite."
