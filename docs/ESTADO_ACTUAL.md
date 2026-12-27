# ESTADO ACTUAL (leer primero)

Última actualización: 2026-12-27 por Muse Ember 1.1 (OpenCode), a petición del usuario de ejecutar todo lo ejecutable.

## Hecho
- Base curada de 12 categorías (`data/database/curated`), 161 preguntas bilingües validadas (0 inválidas).
- Scripts: `scripts/build_index.py`, `ingest_raw.py`, `validate_db.py`.
- Prompts de runtime en `app/prompt_templates/` (no se tocaron).
- P01: `app/config.py`, `app/logging_setup.py`, `requirements.txt`, `pytest.ini`.
- P02: `app/data_store.py` adapta el esquema real (`en.question/answer/key_points`, niveles junior/semi_senior/senior) — ver T02.
- P03: `app/session_store.py` SQLite con 3 tablas y anonimización.
- P04: `app/tools.py` (5 herramientas), `app/personas.json` (6), `app/rules/forbidden.json`.
- P05: `app/llm_client.py` con topes, aprobación `approved`, dry sin gasto (sin SDK: urllib).
- P06: `app/conversation.py` (bucle, máx. 14 turnos, `call.json` + SQLite).
- P07: `app/code_checks.py` (reglas deterministas por turno).
- P08: `app/judge.py` + `run_sim.py`; suite dry 9/9 pass, 0 violaciones.
- P10 (autoverificación del mismo agente): 32/32 tests, sin claves en repo ni logs, archivos privados fuera de git. Falta el verificador independiente.
- P13: README final en inglés con resultados reales y límites honestos.
- Trazabilidad T01–T08, T10, T13 en `docs/trazabilidad/` (privado).

## Siguiente
P09 (primera corrida real con modelo) — bloqueado hasta que el usuario escriba `approved` y entregue URL + nombre del modelo SenseNova. Después: P11 (cerebro afina prompts) y P12 (adaptador Twilio, cuando den el cupo).

## Decisiones
- Simulador por texto primero. Twilio queda para cuando den el cupo (Twilio dijo que es una medida interna por estar en Ecuador).
- Modelo: SenseNova, API compatible con OpenAI. Faltan URL y nombre exacto del modelo.
- Base de datos: JSON en memoria para preguntas; SQLite para sesiones. Sin Supabase.
- Se quitó "pronunciación" del puntaje: no se mide con texto.
- Herramientas: de 7 a 5.
- P02: el esquema real de los JSON manda; el código se adaptó (alias beginner/intermediate/advanced = junior/semi_senior/senior).
- Dry: el cliente no usa SDK (urllib de la stdlib) para no sumar dependencias.

## Pendiente del usuario
- URL y nombre del modelo de SenseNova.
- Escribir `approved` antes de cada corrida con modelo real.

## Riesgos abiertos
- No se sabe si el hackathon exige Agent Connect/Twilio en la entrega. Revisar las reglas (ver `docs/CUMPLIMIENTO.md`: la entrega exige llamada real; el simulador es solo para probar sin gastar).
- Licencia de los datos de `data/raw` sin revisar (por eso no se suben).
