#!/bin/bash
# backup.sh — pack a folder into a dated backup file, then tidy up old ones.

source_dir="$HOME/Documents"
backup_dir="$HOME/backups"
keep_days=14

# Make sure the place we store backups actually exists.
mkdir -p "$backup_dir"

# Build a file name that includes today's date, like backup-2026-07-26.tar.gz
stamp=$(date +%Y-%m-%d)
archive="$backup_dir/backup-$stamp.tar.gz"

# Squash the whole folder into one compressed file.
make_backup() {
    tar -czf "$archive" "$source_dir"
}

make_backup

# Did the backup file really appear?
if [ -f "$archive" ]; then
    echo "Backup saved to $archive"
else
    echo "Something went wrong - no backup was made."
    exit 1
fi

# Throw away backups older than two weeks.
find "$backup_dir" -name "backup-*.tar.gz" -mtime +14 -delete

# Count how many backups are left on the shelf.
count=0
for file in "$backup_dir"/backup-*.tar.gz; do
    count=$((count + 1))
done
echo "There are now $count backups in $backup_dir"
