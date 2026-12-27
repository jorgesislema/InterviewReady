# ESTADO ACTUAL (leer primero)

Última actualización: 2026-12-27 por el cerebro (Kiro).

## Hecho
- Base curada de 12 categorías (`data/database/curated`).
- Scripts: `scripts/build_index.py`, `ingest_raw.py`, `validate_db.py`.
- Primer commit en GitHub. README, `.gitignore`, `.env.example`.
- Prompts de runtime en `app/prompt_templates/` (interviewer_agent, candidate_agent, user_simulator, judge).
- Prompts de construcción P01 a P13 en `PROMPTS.md` (privado).

## Siguiente
P01 (estructura y entorno).

## Decisiones
- Simulador por texto primero. Twilio queda para cuando den el cupo (Twilio dijo que es una medida interna por estar en Ecuador).
- Modelo: SenseNova, API compatible con OpenAI. Faltan URL y nombre exacto del modelo.
- Base de datos: JSON en memoria para preguntas; SQLite para sesiones. Sin Supabase.
- Se quitó "pronunciación" del puntaje: no se mide con texto.
- Herramientas: de 7 a 5.

## Pendiente del usuario
- URL y nombre del modelo de SenseNova.
- Escribir `approved` antes de cada corrida con modelo real.

## Riesgos abiertos
- No se sabe si el hackathon exige Agent Connect/Twilio en la entrega. Revisar las reglas.
- Licencia de los datos de `data/raw` sin revisar (por eso no se suben).
