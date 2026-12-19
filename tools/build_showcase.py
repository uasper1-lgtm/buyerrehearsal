"""Build the anonymous browser-only demo from public training resources."""

from pathlib import Path
from shutil import copyfile

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "buyerrehearsal"
STATIC = APP / "static"
OUT = ROOT / ".local" / "voice-showcase" / "dist"


def publish(source, target):
    dest = OUT / target
    dest.parent.mkdir(parents=True, exist_ok=True)
    copyfile(source, dest)


def build():
    demo = ROOT / "tools" / "showcase"
    publish(demo / "index.html", "index.html")
    publish(demo / "app.js", "static/app.js")
    for path in [
        "assistant.js",
        "mira-model.js",
        "speaker.js",
        "studio.js",
        "icons.js",
        "vision-worker.js",
        "dialogue.css",
        "mira.css",
        "style.css",
        "logo.svg",
        "mira.svg",
        "manrope-cyrillic-wght-normal.woff2",
        "manrope-latin-wght-normal.woff2",
        "lucide-LICENSE.txt",
        "manrope-LICENSE.txt",
        "vendor/THREE-LICENSE.txt",
        "vendor/three.module.js",
        "vendor/three.core.js",
        "vision/vision_bundle.mjs",
        "vision/face.task",
        "vision/pose.task",
        "vision/hand.task",
    ]:
        publish(STATIC / path, "static/" + path)
    for suffix in ("internal", "nosimd_internal"):
        for ext in ("js", "wasm"):
            path = f"vision/wasm/vision_wasm_{suffix}.{ext}"
            publish(STATIC / path, "static/" + path)
    for lang in ("en", "ru", "es", "zh", "kk"):
        for source, folder in ((STATIC, "locales"), (APP / "content", "scenarios")):
            path = f"{folder}/{lang}.json"
            publish(source / path, "static/" + path)


if __name__ == "__main__":
    build()
