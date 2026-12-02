#!/bin/bash
D=/home/agent/backups/brain
pg_dump brain | gzip > $D/brain-$(date +%F).sql.gz && find $D -name 'brain-*.sql.gz' -mtime +14 -delete
