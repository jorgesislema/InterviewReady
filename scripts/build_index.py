#!/usr/bin/env python3
"""
build_index.py — Genera data/database/index.json con estadísticas de la base.
Ejecutar tras ingest_raw.py o tras cualquier cambio en curated/ o imported/.

Uso:  python scripts/build_index.py
"""

import json
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "database"


def main():
    categories = json.loads((DB / "categories.json").read_text(encoding="utf-8"))
    cat_names = {c["id"]: {"en": c["name_en"], "es": c["name_es"]} for c in categories}

    index = {
        "generated_by": "scripts/build_index.py",
        "total_questions": 0,
        "by_category": {},
        "by_level": {},
        "translation": {"complete": 0, "pending": 0},
    }

    for folder, kind in (("curated", "curated"), ("imported", "imported")):
        for path in sorted((DB / folder).glob("*.json")):
            for q in json.loads(path.read_text(encoding="utf-8")):
                index["total_questions"] += 1
                cat = q["category"]
                entry = index["by_category"].setdefault(cat, {
                    "name_en": cat_names.get(cat, {}).get("en", cat),
                    "name_es": cat_names.get(cat, {}).get("es", cat),
                    "total": 0, "with_answer": 0,
                    "by_level": {}, "translation": {"complete": 0, "pending": 0},
                })
                entry["total"] += 1
                if q["en"].get("answer"):
                    entry["with_answer"] += 1
                lvl = q.get("level") or "sin_nivel"
                entry["by_level"][lvl] = entry["by_level"].get(lvl, 0) + 1
                index["by_level"][lvl] = index["by_level"].get(lvl, 0) + 1
                st = q["translation_status"]
                entry["translation"][st] += 1
                index["translation"][st] += 1

    (DB / "index.json").write_text(
        json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"index.json generado: {index['total_questions']} preguntas en "
          f"{len(index['by_category'])} categorías")


if __name__ == "__main__":
    main()
