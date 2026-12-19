"""Create and verify a SQLite backup without recreating the working database."""

import sqlite3
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Back up the local SQLite database and run an integrity check."

    def add_arguments(self, parser):
        parser.add_argument("--out", default=".local/backups", help="Directory for the backup file.")

    def handle(self, *args, **options):
        database = settings.DATABASES["default"]
        if "sqlite3" not in database.get("ENGINE", ""):
            raise CommandError("This command backs up the local SQLite database only.")
        source = Path(database["NAME"])
        if not source.exists():
            raise CommandError(f"Database not found: {source}")
        target_dir = Path(options["out"])
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / f"app-{datetime.now().strftime('%Y%m%d-%H%M%S')}.sqlite3"
        with sqlite3.connect(source) as origin, sqlite3.connect(target) as backup:
            origin.backup(backup)
            integrity = backup.execute("PRAGMA integrity_check").fetchone()
            if not integrity or integrity[0] != "ok":
                raise CommandError(f"Backup failed integrity check: {integrity!r}")
            profiles = backup.execute("SELECT COUNT(*) FROM buyerrehearsal_profile").fetchone()[0]
        self.stdout.write(self.style.SUCCESS(f"Backup: {target} ({profiles} profiles, integrity ok)"))