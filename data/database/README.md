# Interview Ready — Base de datos de preguntas de entrevista

Base de datos multilenguaje (inglés `en` / español `es`) de preguntas de entrevista
tecnológica, curadas a partir de preguntas reales de las principales empresas
(Google, Amazon, Meta, Microsoft, Netflix, Uber, Stripe, etc.).

## Estructura

```
data/database/
├── README.md          ← este documento (esquema)
├── categories.json    ← categorías con nombre en EN/ES y descripción
├── curated/           ← preguntas curadas, bilingües, con nivel y empresa
│   ├── programming.json
│   ├── statistics.json
│   ├── data_analysis.json
│   ├── ai_ml.json
│   ├── devops_sre.json
│   ├── cloud.json
│   ├── product_management.json
│   ├── system_design.json
│   ├── cybersecurity.json
│   ├── frontend.json
│   └── behavioral.json
├── imported/          ← datos normalizados desde data/raw (solo EN, traducción pendiente)
└── index.json         ← estadísticas generadas (no editar a mano)
```

`scripts/ingest_raw.py` limpia `data/raw/` y genera `data/database/imported/`.
`scripts/validate_db.py` valida estructura, duplicados y coherencia.

## Esquema de pregunta

```jsonc
{
  "id": "prog-001",              // único: <prefijo-categoría>-<número>
  "slug": "big-o-notation",      // único, usado en URLs
  "category": "programming",     // id de categories.json
  "level": "junior",             // junior | semi_senior | senior
  "companies": ["Google", "Amazon"],  // empresas donde se pregunta (vacío = genérica)
  "tags": ["complexity"],        // etiquetas libres para búsqueda/filtros
  "en": {
    "question": "...",           // pregunta en inglés
    "answer": "...",             // respuesta modelo en inglés (Markdown permitido)
    "key_points": ["..."]        // puntos clave que el entrevistador quiere oír
  },
  "es": { /* misma estructura, en español; null si traducción pendiente */ },
  "translation_status": "complete" | "pending",
  "source": "curated" | "imported:<archivo-raw>"
}
```

### Reglas

- `id` y `slug` son únicos en toda la base de datos.
- Preguntas curadas: `translation_status: "complete"`, `es` nunca es `null`.
- Preguntas importadas de `data/raw`: `es: null`, `translation_status: "pending"`
  (se traducen por lotes en trabajo futuro; la app muestra el EN con un aviso).
- Niveles: `junior` (0–2 años), `semi_senior` (3–5), `senior` (5+).
- `companies`: empresas de las que la pregunta es reportada; `[]` si es universal.

## Consultar la base de datos

La app debe cargar los JSON y filtrar por `category`, `level`, `companies`, `tags`
y por idioma (`en` / `es`). Ejemplo en Python:

```python
import json, pathlib
db = pathlib.Path("data/database")
questions = []
for f in sorted(db.glob("curated/*.json")) + sorted(db.glob("imported/*.json")):
    questions += json.loads(f.read_text(encoding="utf-8"))
junior_es = [q for q in questions if q["level"] == "junior" and q["es"]]
```
