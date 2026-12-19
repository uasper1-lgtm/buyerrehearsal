"""Run a release behind a single explicitly trusted HTTPS reverse proxy."""

import argparse
import os
import sys
from ipaddress import ip_address
from pathlib import Path

import django
from django.conf import settings
from django.core.management import call_command
from django.db import connections
from waitress import serve

ROOT = Path(__file__).resolve().parents[1]


def main():
    # Redirected output on Windows can default to a code page that does not
    # include the workspace path printed by collectstatic.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prepare", action="store_true", help="Migrate and collect static assets")
    args = parser.parse_args()
    if len(os.environ.get("DJANGO_SECRET_KEY", "").strip()) < 50:
        parser.error("Set DJANGO_SECRET_KEY to a random persistent secret of at least 50 characters.")
    if not os.getenv("PUBLIC_BASE_URL"):
        parser.error("Set PUBLIC_BASE_URL to the public HTTPS origin.")
    try:
        proxy = str(ip_address(os.environ.get("TRUSTED_PROXY", "")))
        host = str(ip_address(os.environ.get("BIND_ADDRESS", "127.0.0.1")))
        port = int(os.getenv("PORT", "8765"))
        if not 1 <= port <= 65535:
            raise ValueError
    except ValueError:
        parser.error("Specify a TRUSTED_PROXY IP, a valid BIND_ADDRESS IP and a valid PORT.")
    if not os.getenv("PGDATABASE") and not os.getenv("SQLITE_PATH"):
        parser.error("Set SQLITE_PATH to a separate release database or set PGDATABASE.")

    sys.path.insert(0, str(ROOT))
    os.environ["DJANGO_SETTINGS_MODULE"] = "buyerrehearsal.config"
    django.setup()
    if args.prepare:
        db = settings.DATABASES["default"]
        if db["ENGINE"] == "django.db.backends.sqlite3":
            Path(db["NAME"]).parent.mkdir(parents=True, exist_ok=True)
        call_command("check", deploy=True)
        call_command("migrate", interactive=False)
        call_command("collectstatic", interactive=False)
        connections.close_all()
    if not (settings.STATIC_ROOT / "app.js").exists():
        parser.error("Missing static assets. Start with --prepare.")

    # Instantiate WhiteNoise only after collectstatic built the directory.
    from buyerrehearsal.wsgi import application

    serve(
        application,
        host=host,
        port=port,
        trusted_proxy=proxy,
        trusted_proxy_headers={"x-forwarded-proto", "x-forwarded-for"},
        clear_untrusted_proxy_headers=True,
        max_request_body_size=settings.DATA_UPLOAD_MAX_MEMORY_SIZE,
    )


if __name__ == "__main__":
    main()
