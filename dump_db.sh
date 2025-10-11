PGPASSWORD=secret pg_dump -U agent -d agentic -h 127.0.0.1 -p 5432 -Fc \
  -f backup_$(date +%F_%H%M).dump
