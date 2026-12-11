# Hoja de ruta — Trabajo final Arquitectura de Software (rama `CICARELLI`)

Repositorio de trabajo: `~/Escritorio/Universidad/tree_based_recommender` (rama `CICARELLI`).
Este archivo lo mantiene la sesión de análisis; la sesión de implementación lo usa como guía.
**El usuario hace los commits él mismo** (uno por paso, para mostrar la evolución).

## Decisiones tomadas

| # | Decisión | Estado |
|---|---|---|
| D1 | Dominio: recomendador de ejercicio para adultos mayores basado en Vivifrail (aprobado por el profesor, rúbrica 1) | ✅ |
| D2 | Mejora de otro estudiante que usamos: **entrada por voz de cheuquel** (rama `cheuquel`, guía `docs/portar_mejora_voz.md`). Atributo: accesibilidad | ✅ |
| D3 | Mejora propia: **explicabilidad contrafactual** sobre el árbol PMML (genérica) | ✅ (alcance en discusión) |
| D4 | No se ofrece la mejora a nadie; si un compañero la pide, se le facilita (dejar guía de portabilidad, como hizo cheuquel). Si nadie la usa, el README lo reporta tal cual | ✅ |
| D5 | LLM: OpenRouter con la clave del profesor (no Gemini) | ✅ |
| D6 | El README incluirá una **guía de uso/portabilidad de nuestra mejora** (estilo `docs/portar_mejora_voz.md` de cheuquel) | ✅ |
| D7 | Alcance de M7 se decide al llegar a M7 | ⏳ |
| D9 | M1: variable simple `PMML_FILE` en `.env` (sin resolver rutas desde la raíz) + huella SHA-256 del PMML en la sesión (aporte propio) | ✅ |
| D8 | Contrato del resultado del motor compatible con DIAZ/Torres (`needs_answer` + `pending_node`) | ✅ |

## Avance

- M0 ✅ (merge de `main`, HEAD `c0c4c62`)
- M1 ✅ implementado (commit `7766b35`), revisado contra la especificación: OK
- M2 ✅ implementado (commit `039b10c`), revisado: 12 pruebas OK sin `.env`
- M3 ✅ implementado (commit `724982a`), revisado: 29 pruebas OK, `load_tree` en main, lector endurecido
- Orden acordado: M6 (Vivifrail) antes que M5/M8 (voz)
- M6 ✅ implementado (commit `b2a95e2`); la prueba manual detectó los puntos 2 y 3 del hotfix
- **M5 redefinido (decisión del usuario):** hotfix con 3 puntos: (1) título "RECOMENDACIÓN ARQUITECTÓNICA" + prueba de regresión; (2) mostrar "Respuesta interpretada" también cuando es indeterminada; (3) pregunta de caídas: un TUG desconocido no cuenta como riesgo (fiel a R3), en todas las copias del nodo de ambos árboles. Especificado en `M5_especificacion.md`. La inyección de la entrada (`InputProvider`) y todo lo de voz se mueve a **M8**
- M5 ✅ implementado (commits `b0474c3`, `5a81c5a`, `500ab67`), revisado: 70 pruebas OK
- **README (decidido):** sección corta al final del README que enlaza a `docs/USO.md` + línea de quién usa a quién. "Quién usa mi mejora": se deja como "—" mientras nadie lo pida; "mejora que uso": cheuquel (voz)
- M9 se absorbe en M7 (contrafactuales en la sesión) y M8 (modalidad en la sesión)
- M8 ✅ implementado (commits `b6d69d1`, `940aa0b`), revisado: 148 pruebas OK, copias idénticas a `origin/cheuquel`. `.env` corregido (Vivifrail v1, COUNTERFACTUALS=on, INPUT_MODE=speech). Rama subida a GitLab
- Evidencias manuales 10-12: caso comparativo v2 tras el fix, voz, fallback a teclado ✅. La prueba del "¿qué pasaría si…?" destapó el bug 3b.3 (el LLM no veía la evidencia de las respuestas); corregido en la sesión de análisis, 149 pruebas OK, commit `1ded7ba`. Falta la evidencia de un what-if aplicado (B+ → B): **la genera la sesión implementadora** con entrada por tubería (el usuario no hará más pruebas manuales)
- M9 ✅ implementado por la sesión implementadora (incluye 3b: `same_as_current`, ejemplo neutro, pregunta según modalidad; `outcome` en todas las entradas de `what_if`; 4xx y respuestas mal formadas → `LLMUnavailableError`), revisado: 167 pruebas OK. Además, la regla de 1ded7ba se reescribió sin ejemplo de dominio (verificado con el LLM real, 3/3). Commits del usuario pendientes: 3b → robustez → `fix(prompt): keep the what-if evidence rule domain-neutral`
- M10 ✅ (commit `94de4a6`, subido). Revisión: el `---` pegado a la línea 6 del profesor la convertía en título; la rúbrica 6 pide el contenido EN el README, no solo enlaces → se agregó al README un resumen de cambios, mejoras y quién usa a quién; hash `94de4a6` en USO §5. Commit del usuario pendiente: `docs(readme): summarize changes and improvements in the README itself`
- (histórico) el usuario genera las evidencias manuales; después la otra sesión hace M9 (robustez) + M10 (documentación) según `M9_M10_especificacion.md`
- M8: especificado en `M8_especificacion.md`. Decisiones: proveedor inyectado en `Conversation.read`; `read_choice` por teclado para s/n; archivos de cheuquel copiados tal cual con `git checkout origin/cheuquel --` (commits de origen en la especificación); copiar sus pruebas y `fakes.py` si corren sin cambios
- M7 ✅ implementado (commit `3d2369d`, un solo commit), revisado: 111 pruebas OK. **Bug pendiente:** en `WhatIfDialog._narrate`, `facts` no incluye el dominio, que sí se entrega al LLM; una narración fiel que diga "60 años" se rechaza y se usa la plantilla. Arreglo: agregar `format_domain(self.domain)` a `facts` + prueba. Commit sugerido: `fix(explain): count the domain text as a fact in the fidelity check`
- M7: especificado en `M7_especificacion.md`. M7a = sensibilidad determinista + `label`; M7b = punto único de lectura `Conversation.read` + fidelidad + diálogo "¿qué pasaría si?". Decisiones: `label` opcional, `COUNTERFACTUALS` off por defecto / on en `.env.example`, máximo 5 preguntas. Antes: (nivel 1 sensibilidad automática / nivel 2 "¿qué pasaría si?" interactivo / nivel 3 comprobación de que el LLM no inventa). Recomendado: M7a = nivel 1, M7b = niveles 2 y 3
- M6: especificado en `M6_especificacion.md`. Decisiones: riesgo de caídas indeterminado → conservador (se trata como riesgo); contraindicación indeterminada → `verificar_contraindicaciones`; v2 = cribado por marcha de 6 m. M6 no debe tocar Python
- M4 ✅ implementado (revisado, 50 pruebas OK); especificado en `M4_especificacion.md` (B liviana: `domain`/`value_hint:<v>`/`description` en PMML, `prompting.render_prompt` de una pasada, `describe_path`, regla `rule_value_hints` en el validador)
- Ideas descartadas o postergadas de M3: advertencias; prueba que valida todos los archivos de `tree/`; invariantes de seguridad del dominio (posible M3b tras M6)

## Documentación (M10): decisiones y guía de estilo

- **No reescribir `README.md`.** La documentación de la rama va en `docs/`, como hizo cheuquel:
  - `docs/USO.md`: guía de la rama (dominio, instalación, variables, árboles, mejoras, evidencias).
  - `docs/portar_mejora_contrafactual.md`: cómo portar nuestra mejora (D6).
- **Riesgo:** la rúbrica 6 exige que los cambios y "quién usa a quién" queden **en README.md**. Propuesta pendiente de confirmar: agregar al final del README una sección corta, sin tocar el texto del profesor, con cada punto de la rúbrica → enlace a `docs/USO.md`, más la línea textual de quién usa a quién.
- **Estilo (inspirado en el tono de cheuquel; no copiar su estructura):**
  - Español, tuteo e imperativo directo ("Edita `.env`…", "Ejecuta…").
  - Frases cortas, técnicas, sin adjetivos de venta.
  - Valores concretos: defaults, valores permitidos y mensajes de consola citados textual.
  - Siempre decir qué pasa cuando algo falla o falta (fallback, mensaje que se ve).
  - Notas breves que justifican decisiones no obvias ("Nota sobre…").
  - Marcar qué es del proyecto base y qué es nuevo en esta rama.
  - Atribución explícita de lo tomado de otras ramas (rama y commit).

## Principio rector (heredado de RecomendAPI / Xiao et al.)

El árbol PMML decide; el LLM solo interpreta respuestas y redacta. El "¿qué pasaría si?" **no** reenvía el prompt con datos nuevos: modifica una copia de las respuestas, vuelve a recorrer el MISMO árbol y compara hojas. El LLM solo redacta la diferencia (con chequeo de fidelidad).

## Mejoras arquitectónicas planificadas

| Id | Mejora | Tipo | Atributo de calidad | Requisito de rúbrica |
|---|---|---|---|---|
| M0 | Merge de `main` (trae la rúbrica) | preparación | — | 2, 6 |
| M1 | Árbol seleccionable desde `.env` (`PMML_FILE`) + `.env.example` | habilitadora | Mantenibilidad / configurabilidad | 3 |
| M2 | Motor multinivel genérico: una pregunta por nodo con su propio `input_field` (`traverse(answers)` + `run(ask)`) | habilitadora | Mantenibilidad (evolución del árbol) | 3 (≥3 niveles) |
| M3 | Validación del PMML al cargar (estructura, valores, hojas con score) | habilitadora | Tolerancia a fallas / verificación de conocimiento | 3 |
| M4 | Prompts genéricos: dominio y `value_hints` leídos del PMML | habilitadora | Bajo acoplamiento | — (regla del profesor) |
| M5 | Inyección de dependencias (LLM, entrada) en Conversation/Recommender | habilitadora | Testabilidad; prerequisito de M8 | — |
| M6 | Dos árboles Vivifrail (v1 SPPB oficial, v2 cribado sin SPPB) + pruebas offline | dominio | Corrección verificable | 3 |
| M7 | Contrafactuales + análisis de sensibilidad (`components/counterfactual.py`, activable en `.env`) | **mejora propia** | Explicabilidad | 4 |
| M8 | Entrada por voz (cheuquel) vía `INPUT_MODE=speech` | **mejora adoptada** | Accesibilidad / usabilidad | 5 |
| M9 | Sesión JSON trazable (PMML usado, respuestas+evidencia, contrafactuales, modalidad) | transversal | Trazabilidad | 3, 4 |
| M10 | README final (dominio, cambios, mejoras, quién usa a quién, evidencias) | documentación | — | 6 |
| (opc.) | Tolerancia a fallas del LLM: JSON roto o valor inválido → aclaración; reintentos ante 429/5xx | opcional | Tolerancia a fallas | — |

Orden propuesto de commits: M0 → M1 → M2 → M3 → M4 → M5 → M6 → M7 → M8 → M9 → M10.

## Borrador de árboles (M6)

v1 `tree/vivifrail_sppb_v1.pmml` (3 niveles):

```
contraindicacion? ── si → derivar_evaluacion_medica
   └ no → banda_sppb (0-3 / 4-6 / 7-9 / 10-12 / indeterminate)
            └ riesgo_caidas (si/no) → A, B, B+, C, C+, D   (en A y D el riesgo solo advierte)
```

v2 `tree/vivifrail_cribado_v2.pmml` (4 niveles): igual, pero si no hay SPPB se pregunta marcha 6 m (>7,5 s / 6–7,5 s / <6 s) → pasaporte estimado (SUPUESTO de RecomendAPI, R2′).
Cada hoja: `score` = pasaporte; extensión `description` con componentes / minutos / frecuencia (de R4–R5 de RecomendAPI).
Caso comparativo: persona sin SPPB → v1 indeterminado, v2 asigna pasaporte.

## Contrato tentativo de M7

- `what_if(engine, answers, changes)` → `{before, after, changed: bool, diff}`; nunca muta `answers`.
- `sensitivity(engine, result)` → por cada paso de la ruta y cada valor alternativo permitido: decisión resultante, o `needs_answer` si la rama nueva pide nodos no respondidos.
- Opcional: modo interactivo (LLM propone el cambio desde texto libre, usuario confirma, árbol decide) y chequeo de fidelidad de la redacción (si menciona decisiones fuera del resultado → plantilla determinista).

## Abierto

- Alcance de M7: ¿solo sensibilidad automática o también modo interactivo + fidelidad?
- Quién usa nuestra mejora (depende de que un compañero lo pida).
