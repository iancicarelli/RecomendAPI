# RecomendAPI: contexto para Claude Code

## Qué es

Prototipo que recomienda un plan semanal de ejercicio para personas de 60 años o más, basado en Vivifrail, y lo explica con contrafactuales. Es parte del proyecto de título del usuario (prevención del neuroenvejecimiento con ejercicio y telemedicina). Usa solo datos ficticios y no diagnostica.

## Dos ramas para comparar (decidido el 11-12-2026)

- **`main`**: versión original. Reglas R1–R6 en Python (`app/rules.py`), FastAPI, interfaz web y Gemini. **No se toca.**
- **`develop`**: reescritura con la arquitectura del trabajo final del ramo Arquitectura de Software (UFRO). Un **árbol PMML decide**, el LLM interpreta y redacta, y la persona confirma. El usuario quiere comparar ambas ramas como trabajo de ingeniería.

**Guía de trabajo:** [`docs/develop/especificacion_develop.md`](docs/develop/especificacion_develop.md). Tiene las decisiones E1–E5, la API, la estructura objetivo y los hitos D0–D9, cada uno con su commit sugerido. El README de `develop` describe el diseño y una tabla de estado. Actualiza esa tabla al cerrar cada hito.

## Reglas de trabajo

- **No hagas commits.** Los hace el usuario, uno por hito, para mostrar la evolución. Al terminar un hito, detente, informa cuántas pruebas pasan y propón el mensaje de commit.
- **Reescribe; no copies código** de `~/Escritorio/Universidad/tree_based_recommender`. Su motor base y sus prompts vienen del repositorio del profesor. Puedes leerlo como referencia de diseño, rama `CICARELLI`.
  - **Excepción:** los PMML `tree/vivifrail_sppb_v1.pmml` y `tree/vivifrail_cribado_v2.pmml` son del usuario. Cópialos y cambia el `extender` de `architecture-recommender` a `recomendapi`.
- **Voz:** implementación propia con faster-whisper local. No copies ni mires el código de voz del otro repositorio (`components/speech_input.py` e `input_provider.py`). Por decisión del usuario, no se cita a otro estudiante: es exploratorio.
- **LLM:** OpenRouter por ahora, con la clave **propia** del usuario, para investigar. Debe poder cambiarse con `LLM_PROVIDER=openrouter|gemini`. Nunca escribas claves fuera de `.env`.
- Las pruebas (`pytest -q`) no usan red ni claves.
- **Prompts genéricos:** sin texto del dominio. El dominio, los significados de los valores y las descripciones vienen del PMML.
- Para la documentación: español y frases cortas. A quien lee los docs se le habla de tú. Los textos de la aplicación para la persona mayor van en "usted".

## Lecciones del ramo (ya incluidas en la especificación; no las repitas como errores)

1. **El motor base reutilizaba la respuesta de la raíz en todos los niveles.** Cada nodo debe usar su propio `input_field`.
2. **Una TUG desconocida no cuenta como riesgo de caídas.** Está corregido en los PMML. Una prueba debe verificarlo.
3. **Comprobación de fidelidad:** los hechos deben incluir **todo** lo que el prompt le entrega al LLM, también el texto del dominio. Si no, una narración fiel que dice "60 años" se rechaza.
4. **"¿Qué pasaría si…?":** el extractor necesita **lo que la persona dijo** (la evidencia), no solo el valor. Con solo `riesgo_caidas = si`, la pregunta "¿y si no me hubiera caído?" daba `unclear`, porque el LLM no sabía si había otros criterios. Los criterios que no se mencionaron cuentan como ausentes.
5. **Cambio igual a la respuesta actual:** debe dar `same_as_current` con su propio mensaje, no "No entendí". El ejemplo de "No entendí" debe ser neutro y salir del árbol.
6. **Una regla nueva en un prompt no puede traer un ejemplo del dominio.** Ya pasó una vez.
7. **Whisper se equivoca:** transcribió "es 12" en lugar de "cinco" y "tujo" en lugar de "TUG". Por eso la persona revisa el texto transcrito antes de interpretarlo, y el prompt tolera pequeños errores de transcripción.
8. **Robustez:**
   - una salida inválida del LLM vale como una aclaración más;
   - hay 2 reintentos ante 429, 5xx, timeout y error de conexión;
   - otro 4xx o una respuesta mal formada lanza `LLMUnavailableError`;
   - sin LLM, la recomendación sale del árbol.

## Datos útiles

- Árboles: v1 tiene 3 niveles y 15 hojas; v2 tiene 4 niveles y 22 hojas. Caso comparativo (SPPB desconocido, marcha intermedia, sin caídas): v1 → `evaluacion_pendiente`, v2 → `C`.
- Caso de contrafactual: SPPB 4–6 con dos caídas → B+; "¿y si no me hubiera caído?" → B.
- `docs/trabajo_final/` contiene las especificaciones del ramo (M1–M10) y la hoja de ruta: historial de referencia, no instrucciones para `develop`.

## Estado al 11-12-2026

- Pendiente de commit del usuario: `README.md` de `develop`, `docs/develop/especificacion_develop.md` y este archivo.
- Siguiente: **D0 y D1** de la especificación.
