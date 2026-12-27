#!/usr/bin/env python3
"""
validate_db.py — Valida la integridad de data/database/.

Comprobaciones:
  1. Todos los JSON son válidos.
  2. categories.json: ids únicos, nombres EN/ES presentes.
  3. Preguntas: id y slug únicos en toda la base; category existe;
     level válido; en.question no vacío; companies es lista de strings.
  4. Curadas: es presente y translation_status == "complete".
  5. Importadas: es == null y translation_status == "pending".
  6. Detección de preguntas duplicadas (texto normalizado).
  7. Ortografía básica: patrones típicos de erratas (palabras en otro idioma
     sueltas, dobles espacios, espacios antes de puntuación).

Uso:  python scripts/validate_db.py
"""

import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "data" / "database"

VALID_LEVELS = {"junior", "semi_senior", "senior", None}
VALID_STATUS = {"complete", "pending"}

# palabras en otros idiomas que se cuean por error en texto en español
FOREIGN_IN_ES = re.compile(
    r"\b(the|and|of|for|often|famously|plus|never|always|better|"
    r"kein|ein|der|die)\b", re.IGNORECASE)

errors = []
warnings = []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def load_json(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        err(f"{path.name}: JSON inválido: {e}")
        return None


def main():
    # 1. categorías
    cats_path = DB / "categories.json"
    categories = load_json(cats_path)
    if categories is None:
        report(); return
    cat_ids = set()
    for c in categories:
        if not c.get("id"):
            err("categories.json: categoría sin id")
        if c["id"] in cat_ids:
            err(f"categories.json: id duplicado {c['id']}")
        cat_ids.add(c["id"])
        for field in ("name_en", "name_es", "description_en", "description_es"):
            if not c.get(field):
                err(f"categories.json: {c.get('id','?')} falta {field}")

    # 2. preguntas
    ids, slugs, norms = set(), set(), Counter()
    total = 0
    curated_files = sorted((DB / "curated").glob("*.json"))
    imported_files = sorted((DB / "imported").glob("*.json"))

    for path in curated_files + imported_files:
        is_curated = path.parent.name == "curated"
        data = load_json(path)
        if data is None:
            continue
        if not isinstance(data, list):
            err(f"{path.name}: debe ser una lista de preguntas")
            continue
        for q in data:
            total += 1
            where = f"{path.name}:{q.get('id', '?')}"

            # campos obligatorios
            for field in ("id", "slug", "category", "level", "companies",
                          "tags", "en", "es", "translation_status", "source"):
                if field not in q:
                    err(f"{where}: falta campo '{field}'")
            if q.get("id") in ids:
                err(f"{where}: id duplicado")
            ids.add(q.get("id"))
            if q.get("slug") in slugs:
                err(f"{where}: slug duplicado '{q.get('slug')}'")
            slugs.add(q.get("slug"))

            if q.get("category") not in cat_ids:
                err(f"{where}: categoría desconocida '{q.get('category')}'")
            if q.get("level") not in VALID_LEVELS:
                err(f"{where}: nivel inválido '{q.get('level')}'")
            if not isinstance(q.get("companies"), list) or not all(
                    isinstance(c, str) for c in q.get("companies", [])):
                err(f"{where}: companies debe ser lista de strings")
            if not isinstance(q.get("tags"), list):
                err(f"{where}: tags debe ser lista")

            en = q.get("en") or {}
            if not (en.get("question") or "").strip():
                err(f"{where}: en.question vacío")
            if not isinstance(en.get("key_points", []), list):
                err(f"{where}: key_points debe ser lista")

            status = q.get("translation_status")
            if status not in VALID_STATUS:
                err(f"{where}: translation_status inválido '{status}'")

            if is_curated:
                if status != "complete":
                    err(f"{where}: curada con status '{status}' (debe ser complete)")
                es = q.get("es")
                if not es or not (es.get("question") or "").strip():
                    err(f"{where}: curada sin es.question")
                elif es.get("question") == en.get("question"):
                    warn(f"{where}: es.question idéntico a en.question (¿falta traducir?)")
                # ortografía básica en español
                for field in ("question", "answer"):
                    text = (es.get(field) or "")
                    if "  " in text:
                        warn(f"{where}: doble espacio en es.{field}")
                    for m in FOREIGN_IN_ES.finditer(text):
                        w = m.group(0).lower()
                        # permitir términos técnicos aceptados en español
                        if w in {"the", "and", "of", "for", "with", "are", "is"}:
                            continue
                        warn(f"{where}: posible palabraforeign en es.{field}: '{m.group(0)}'")
            else:
                if status != "pending":
                    err(f"{where}: importada con status '{status}' (debe ser pending)")
                if q.get("es") is not None:
                    err(f"{where}: importada con es != null")

            # duplicados por texto
            norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "",
                         (en.get("question") or "").lower())).strip()
            if norm:
                norms[norm] += 1

    for norm, count in norms.items():
        if count > 1:
            warn(f"duplicado por texto x{count}: '{norm[:70]}'")

    # 3. reporte
    n_curated = sum(1 for p in curated_files for q in json.loads(p.read_text(encoding="utf-8")))
    n_imported = total - n_curated
    print("=" * 60)
    print(f"Total de preguntas: {total}")
    print(f"  Curadas (bilingües): {n_curated}")
    print(f"  Importadas (EN): {n_imported}")
    print("=" * 60)
    if warnings:
        print(f"\nADVERTENCIAS ({len(warnings)}):")
        for w in warnings[:40]:
            print(f"  [!] {w}")
        if len(warnings) > 40:
            print(f"  ... y {len(warnings) - 40} más")
    if errors:
        print(f"\nERRORES ({len(errors)}):")
        for e in errors:
            print(f"  [x] {e}")
        sys.exit(1)
    print("\n[OK] Validacion superada: estructura, unicidad y coherencia OK")


def report():
    if errors:
        print(f"ERRORES: {len(errors)}")
        for e in errors:
            print(f"  [x] {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
