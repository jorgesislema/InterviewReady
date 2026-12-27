#!/usr/bin/env python3
"""
ingest_raw.py — Limpia y normaliza los datos crudos de data/raw/ hacia el
esquema de data/database/imported/.

Fuentes:
  - questions.json                    → preguntas frontend con respuestas (EN)
  - questions.csv                     → banco prepin.ai (producto/comportamental/técnico, EN)
  - full_interview_questions_dataset.csv → mixto; se filtran filas generadas sin sentido
  - interviews_dataset.json           → preguntas técnicas sin respuesta (EN)

Reglas de limpieza:
  - Deduplicación por texto de pregunta normalizado (prioridad a fuentes con respuesta).
  - Filas "Explain the difference between X and Y" se conservan solo si X e Y
    pertenecen al mismo grupo de conceptos (el resto es ruido autogenerado).
  - Entradas que no parecen pregunta (afirmaciones/respuestas sueltas) se descartan.
  - Categorías vacías se infieren por palabras clave.

Uso:  python scripts/ingest_raw.py
"""

import csv
import json
import re
import sys
import unicodedata
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "database" / "imported"
OUT.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------- utilidades

def slugify(text: str, maxlen: int = 60) -> str:
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    text = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return text[:maxlen] or "question"


def normalize_for_dedup(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", "", text.lower())).strip()


QUESTION_STARTERS = (
    "what", "why", "how", "when", "where", "who", "which", "can", "could",
    "would", "should", "do", "does", "did", "are", "is", "was", "were",
    "explain", "describe", "tell", "give", "share", "walk", "design",
    "compare", "different", "difference", "name", "list", "define", "write",
)


def looks_like_question(text: str) -> bool:
    t = text.strip().lower()
    if not t:
        return False
    if "?" in t:
        return True
    first = t.split()[0].strip("*#\"'").rstrip(",.:")
    return first in QUESTION_STARTERS


# grupos de conceptos comparables para filtrar "Explain the difference"
CONCEPT_GROUPS = [
    {"list", "array", "linked list", "stack", "queue", "hashmap", "dictionary"},
    {"inheritance", "encapsulation", "polymorphism", "interface", "lambda function"},
    {"multithreading", "deadlock", "garbage collection", "virtual memory",
     "pointers", "exception handling"},
    {"rest api", "sql injection", "big o notation", "binary search",
     "merge sort", "recursion"},
]


def valid_difference_pair(a: str, b: str) -> bool:
    a, b = a.strip().lower(), b.strip().lower()
    for group in CONCEPT_GROUPS:
        if a in group and b in group:
            return True
    return False


# mapeo de categorías del CSV de prepin.ai a nuestra taxonomía
CATEGORY_MAP = {
    "product design": "product_management",
    "product strategy": "product_management",
    "execution": "product_management",
    "estimation": "product_management",
    "program sense": "product_management",
    "behavioral": "behavioral",
    "system design": "system_design",
    "algorithms": "programming",
    "data structures": "programming",
    "coding": "programming",
    "technical": "programming",
    "concept": "programming",
    "machine learning": "ai_ml",
    "sql": "data_analysis",
    "statistics": "statistics",
    "experimentation": "statistics",
    "analytical": "data_analysis",
}

BEHAVIORAL_HINTS = ("share an experience", "tell me about", "describe a",
                    "give an example", "provide an example", "walk me through")
ALGO_HINTS = ("problem", "algorithm", "array", "sum", "sort", "triplet",
              "quadruple", "partition", "complexity", "implement")


def infer_category(question: str, short_answer: str = "") -> str:
    text = (question + " " + short_answer).lower()
    if any(h in text for h in BEHAVIORAL_HINTS):
        return "behavioral"
    if any(h in text for h in ALGO_HINTS):
        return "programming"
    return "product_management"  # prepin.ai es un banco de preguntas de producto


FRONTEND_HINTS = ("javascript", " js ", "react", "angular", "vue", "css",
                  "html", "dom", "browser", "frontend", "front-end", "node",
                  "typescript", "jsx", "webpack", "accessibility", "aria")


def is_frontend_question(text: str) -> bool:
    t = " " + text.lower() + " "
    return any(h in t for h in FRONTEND_HINTS)


# ---------------------------------------------------------------- constructores

def make_record(slug: str, question: str, answer, companies, category,
                level, tags, source, url=None, key_points=None):
    return {
        "id": None,  # se asigna al final
        "slug": slug,
        "category": category,
        "level": level,
        "companies": companies,
        "tags": tags,
        "en": {
            "question": question.strip(),
            "answer": answer.strip() if isinstance(answer, str) else None,
            "key_points": key_points or [],
        },
        "es": None,
        "translation_status": "pending",
        "source": source,
        "url": url,
    }


def load_curated():
    """Carga las preguntas curadas para respetar sus slugs y evitar duplicados."""
    curated_dir = ROOT / "data" / "database" / "curated"
    slugs, questions = set(), set()
    for path in curated_dir.glob("*.json"):
        for q in json.loads(path.read_text(encoding="utf-8")):
            slugs.add(q["slug"])
            questions.add(normalize_for_dedup(q["en"]["question"]))
    return slugs, questions


def load_sources():
    """Devuelve (registros, seen) con deduplicación global."""
    curated_slugs, curated_questions = load_curated()
    records = []
    seen = {}  # texto normalizado → índice en records

    def add(rec):
        key = normalize_for_dedup(rec["en"]["question"])
        if not key or len(key) < 10:
            return
        if key in curated_questions:
            return  # la versión curada (bilingüe) ya la tiene
        if key in seen:
            # preferir el registro con respuesta
            if rec["en"]["answer"] and not records[seen[key]]["en"]["answer"]:
                records[seen[key]] = rec
            return
        seen[key] = len(records)
        records.append(rec)

    # 1) questions.json — frontend con respuestas (mayor prioridad)
    qj = json.loads((RAW / "questions.json").read_text(encoding="utf-8"))
    for item in qj:
        exp = item.get("expertise", 0)
        level = "junior" if exp == 0 else "semi_senior"
        add(make_record(
            slug=slugify(item.get("name", item["question"])),
            question=item["question"],
            answer=item.get("answer", ""),
            companies=[],
            category="frontend",
            level=level,
            tags=item.get("tags", []),
            source="imported:questions.json",
            key_points=item.get("goodToHear", []),
        ))

    # 2) questions.csv — banco prepin.ai
    with open(RAW / "questions.csv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            q = row["question"].strip()
            if not looks_like_question(q):
                continue
            cat = CATEGORY_MAP.get(row["category"].strip().lower())
            if not cat:
                cat = infer_category(q, row.get("short_answer", ""))
            companies = [c.strip() for c in row["companies"].split(";") if c.strip()]
            add(make_record(
                slug=row["slug"].strip() or slugify(q),
                question=q,
                answer=row.get("short_answer", ""),
                companies=companies,
                category=cat,
                level=None,
                tags=[row["category"]] if row["category"] else [],
                source="imported:questions.csv",
                url=row.get("url") or None,
            ))

    # 3) full_interview_questions_dataset.csv — filtrar ruido autogenerado
    with open(RAW / "full_interview_questions_dataset.csv", encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f):
            q = row["question"].strip()
            if not looks_like_question(q):
                continue
            m = re.match(r"Explain the difference between (.+?) and (.+?)\.?$", q)
            if m and not valid_difference_pair(m.group(1), m.group(2)):
                continue  # par de conceptos sin relación: ruido
            add(make_record(
                slug=slugify(q),
                question=q,
                answer="",
                companies=[],
                category="behavioral",
                level=None,
                tags=[row.get("category", "")],
                source="imported:full_interview_questions_dataset.csv",
            ))

    # 4) interviews_dataset.json — preguntas técnicas sin respuesta
    ij = json.loads((RAW / "interviews_dataset.json").read_text(encoding="utf-8"))
    for item in ij:
        q = item["response"].strip()
        if not looks_like_question(q):
            continue
        add(make_record(
            slug=slugify(q),
            question=q,
            answer="",
            companies=[],
            category="frontend" if is_frontend_question(q) else "programming",
            level=None,
            tags=[],
            source="imported:interviews_dataset.json",
        ))

    return records


def assign_ids_and_slugs(records):
    curated_slugs, _ = load_curated()
    used_slugs = set(curated_slugs)
    for rec in records:
        slug = rec["slug"]
        base = slug
        n = 2
        while slug in used_slugs:
            slug = f"{base}-{n}"
            n += 1
        rec["slug"] = slug
        used_slugs.add(slug)

    # ids por categoría, ordenados y consecutivos
    by_cat = {}
    for rec in records:
        by_cat.setdefault(rec["category"], []).append(rec)
    for cat, recs in by_cat.items():
        prefix = {"programming": "imp-prog", "statistics": "imp-stat",
                  "data_analysis": "imp-data", "ai_ml": "imp-ml",
                  "ai_security": "imp-ais",
                  "devops_sre": "imp-devops", "cloud": "imp-cloud",
                  "product_management": "imp-pm", "system_design": "imp-sys",
                  "cybersecurity": "imp-sec", "frontend": "imp-fe",
                  "behavioral": "imp-beh"}.get(cat, "imp")
        recs.sort(key=lambda r: r["en"]["question"].lower())
        for i, rec in enumerate(recs, 1):
            rec["id"] = f"{prefix}-{i:04d}"
    return records


def main():
    records = assign_ids_and_slugs(load_sources())

    # limpiar campos vacíos
    for rec in records:
        if not rec["companies"]:
            rec["companies"] = []
        if rec["en"]["answer"] == "":
            rec["en"]["answer"] = None
        if not rec["tags"]:
            rec["tags"] = []
        if rec["url"] is None:
            rec.pop("url", None)

    # escribir un archivo por categoría
    by_cat = {}
    for rec in records:
        by_cat.setdefault(rec["category"], []).append(rec)
    for cat, recs in by_cat.items():
        (OUT / f"{cat}.json").write_text(
            json.dumps(recs, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # estadísticas
    total = len(records)
    with_answer = sum(1 for r in records if r["en"]["answer"])
    print(f"Importados: {total} preguntas únicas")
    print(f"  Con respuesta: {with_answer}")
    for cat, recs in sorted(by_cat.items()):
        print(f"  {cat}: {len(recs)}")
    print(f"Escritos en {OUT}/")


if __name__ == "__main__":
    main()
