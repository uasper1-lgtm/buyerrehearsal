#!/usr/bin/env python3
"""Render research/01_source_registry.json as a review table.

Keeps the human-readable registry derived, never hand-edited, so a licence
change cannot silently diverge between the JSON and the table.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
reg = json.loads((ROOT / "01_source_registry.json").read_text(encoding="utf-8"))


def rights(r: dict) -> str:
    keys = ["analysis", "train", "redistribute", "commercial"]
    return " ".join("+" if r.get(k) else "−" for k in keys)


lines = [
    "# Реестр источников и прав (производная таблица)",
    "",
    f"Сгенерировано из `01_source_registry.json` ({reg['generated_at']}). Не редактировать вручную.",
    "",
    "Права: `analysis train redistribute commercial`; `+` разрешено, `−` запрещено или неизвестно.",
    "«Неизвестно» = все четыре минуса (правило из `03_labeling_rules.md`).",
    "",
    "| id | тип | название | лицензия | доступ | объём | права | решение |",
    "|---|---|---|---|---|---|---|---|",
]

for e in reg["entries"]:
    count = e.get("count", {})
    volume = count.get("value")
    volume = (f"{volume:,}".replace(",", " ") + " " + count.get("unit", "")) if volume is not None else count.get("unit", "—")
    lines.append(
        "| {id} | {t} | [{n}]({u}) | {lic} | {acc} | {vol} {unit} | `{r}` | {dec} |".format(
            id=e["id"],
            t=e["type"],
            n=e["name"].replace("|", "/"),
            u=e["url"],
            lic=e.get("license", {}).get("spdx", "N/A"),
            acc=e.get("access", "—"),
            vol="",
            unit=volume,
            r=rights(e["rights"]) if e["type"] == "corpus" else "n/a",
            dec=e.get("decision", "—"),
        )
    )

lines += ["", "## Ограничения по каждой записи", ""]
for e in reg["entries"]:
    restr = e.get("restrictions") or ([e["note"]] if e.get("note") else [])
    if not restr:
        continue
    lines.append(f"**{e['id']}**")
    lines.extend(f"- {x}" for x in restr)
    lines.append("")

(ROOT / "01_source_registry.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
print(f"wrote 01_source_registry.md with {len(reg['entries'])} entries")