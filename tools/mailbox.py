"""Read the local development mailbox written by Django's file-based backend.

Usage: python tools/mailbox.py [--dir .local/mail] [--last 3] [--links]
This tool is for local development only. Never point it at production mail.
"""

import argparse
import email
import re
from email import policy
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", default=".local/mail")
    parser.add_argument("--last", type=int, default=5)
    parser.add_argument("--links", action="store_true")
    args = parser.parse_args()
    root = Path(args.dir)
    files = sorted(root.glob("*.log"))
    if not files:
        print(f"No messages in {root}")
        return
    for path in files[-args.last :]:
        message = email.message_from_bytes(path.read_bytes(), policy=policy.default)
        body = message.get_body(preferencelist=("plain",))
        text = body.get_content() if body else ""
        print(f"{message['Date']} · {message['Subject']} · {message['To']}")
        if args.links:
            for link in re.findall(r"https?://\S+", text):
                print(f"  {link}")
        else:
            print("  " + text.strip().splitlines()[-1][:160])


if __name__ == "__main__":
    main()