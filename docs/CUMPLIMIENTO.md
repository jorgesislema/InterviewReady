# CUMPLIMIENTO — Twilio Voice AI Hackathon

Revisado: 2026-12-27. Fuente: reglas oficiales pegadas por el usuario. Verificar siempre en la página oficial.

## Fechas (hora de Ecuador, GMT-5)
- Pedir cupón de $25: antes del 22 ene 2027, 3:00 p. m. (12:00 PT). Procesan en 3 días hábiles. NO procesan pedidos del 23 dic al 4 ene.
- Entrega final: 25 ene 2027, 7:00 p. m. (5:00 p. m. PT). Plan: entregar el 23 ene.
- Evaluación de jueces: 4 a 16 feb 2027. El número debe seguir funcionando.
- El cupón vence el 25 ene. Después de esa fecha el número y la llamada cuestan dinero.

## Lista
| Regla | Estado |
|---|---|
| Ecuador no está excluido (Brasil, Quebec, Rusia, Crimea, Cuba, Irán, Corea del Norte sí) | Cumple |
| Mayor de edad en su país | Confirmar por cada miembro |
| Agente de voz en tiempo real con Conversation Relay, Agent Connect, Media Streams o SIP | FALTA |
| Número de teléfono para que los jueces llamen (o disparador de llamada saliente) | FALTA |
| Repo público con licencia abierta visible | Licencia MIT agregada. Repo público: confirmar en GitHub (About) |
| Video de menos de 3 min en YouTube, llamada en vivo en los primeros 10 a 15 s | FALTA |
| Descripción: qué hace, para quién, cómo usa Twilio | FALTA |
| Todo en inglés | README en inglés; video y descripción en inglés |
| Video sin música ni marcas de terceros con derechos | Tener en cuenta al grabar |
| Proyecto nuevo o muy cambiado; explicar qué se hizo en el período | Repo nuevo (commits de dic 2026) |
| Datos de terceros con permiso de uso | RIESGO: revisar licencias de data/raw |
| Trabajo original, sin violar derechos | Cumple si las licencias de datos están bien |
| Pista elegida | Pista 1 (agente con trabajo real) |

## Lo que cambia en el plan
1. El simulador NO sirve como entrega. Solo sirve para probar sin gastar. La entrega exige una llamada real a un número de Twilio.
2. Una cuenta de prueba de Twilio no sirve para los jueces: solo llama a números verificados y Conversation Relay no está en pruebas. Hay que subir la cuenta de nivel. Verificar en la documentación de Twilio.
3. Conversation Relay deja traer tu propio modelo de IA. Se puede usar SenseNova con texto. No hace falta OpenAI Realtime.
4. Pagar la llamada: el cupón cubre hasta el 25 ene. Los jueces prueban hasta el 16 feb. Hay que tener saldo propio para ese tiempo, o decir en el video y la descripción cómo se prueba.
5. El servidor debe estar siempre despierto (Render gratis se duerme).
6. P12 (adaptador Twilio) pasa de "después" a "obligatorio", con fecha.

## Calendario propuesto
- Hasta 31 dic: P01 a P08 (simulador en seco).
- 2 a 4 ene: P09 (primera corrida real con modelo) y pedir el cupón (formulario) el 5 ene.
- 5 a 15 ene: P12 Twilio con número real.
- 16 a 20 ene: pruebas con llamadas reales, afinar prompts.
- 21 a 22 ene: grabar video, subirlo a YouTube.
- 23 ene: entregar.
