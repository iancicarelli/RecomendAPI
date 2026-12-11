# Especificación M6 — Árboles Vivifrail v1 y v2

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M4 hecho; 50 pruebas OK).
**No hacer commits**: el usuario los hace. Al terminar, detenerse y proponer el mensaje de commit.
Fuente del conocimiento: `~/Escritorio/Proyectos-Portafolios/RecomendAPI/app/rules.py`, `models.py` y `catalog.py` (reglas R1–R5).

## Principio clave: M6 no toca Python

Todo el dominio entra como **contenido PMML** usando la convención ya implementada (M2 recorrido, M3 validación, M4 `domain`/`value_hint:<v>`/`description`).
**Si para que funcione hace falta cambiar algún `.py` de `components/` o `main.py`, detenerse y reportarlo**: significaría que la arquitectura no es genérica. Ese es el argumento central del trabajo: cambiar de dominio es cambiar un PMML.
Archivos nuevos: dos PMML y un archivo de pruebas. También se actualiza `.env.example`.

## Decisiones de dominio (tomadas por el usuario)

| # | Decisión |
|---|---|
| V1 | Riesgo de caídas `indeterminate` → **conservador**: se trata como si hubiera riesgo (misma letra que `si`, con su propia hoja que explica que el riesgo no está confirmado). Coherente con R1/R3: primero lo riesgoso |
| V2 | Contraindicación `indeterminate` → hoja propia `verificar_contraindicaciones` (confirmar con el médico antes de iniciar), distinta de `derivar_evaluacion_medica` |
| V3 | v2 = v1 + cribado por marcha de 6 m cuando falta el SPPB (supuesto R2′ de RecomendAPI) |

## Campos (DataDictionary)

| Campo | Valores | Uso |
|---|---|---|
| `contraindicacion` | `si`, `no`, `indeterminate` | Nivel 1 (R1) |
| `banda_sppb` | `0-3`, `4-6`, `7-9`, `10-12`, `indeterminate` | Nivel 2 (R2) |
| `riesgo_caidas` | `si`, `no`, `indeterminate` | Nivel 3 (R3) |
| `marcha_6m` (solo v2) | `lenta`, `intermedia`, `normal`, `indeterminate` | Nivel 3 de v2 cuando falta el SPPB (R2′) |
| `pasaporte` (objetivo) | `A`, `B`, `B+`, `C`, `C+`, `D`, `derivar_evaluacion_medica`, `verificar_contraindicaciones`, `evaluacion_pendiente` | `score` de las hojas |

Ningún valor puede contener comas. `numberOfFields`: v1 = 4, v2 = 5.

## v1 — `tree/vivifrail_sppb_v1.pmml` (`modelName="VivifrailSPPB_v1"`, 3 niveles, 15 hojas)

```
contraindicacion
├─ si            → derivar_evaluacion_medica
├─ indeterminate → verificar_contraindicaciones
└─ no → banda_sppb
        ├─ 0-3   → riesgo_caidas → si: A · no: A · indeterminate: A        (en A el riesgo solo agrega supervisión)
        ├─ 4-6   → riesgo_caidas → si: B+ · no: B · indeterminate: B+
        ├─ 7-9   → riesgo_caidas → si: C+ · no: C · indeterminate: C+
        ├─ 10-12 → riesgo_caidas → si: D · no: D · indeterminate: D        (en D el riesgo solo agrega advertencia)
        └─ indeterminate → evaluacion_pendiente
```

## v2 — `tree/vivifrail_cribado_v2.pmml` (`modelName="VivifrailCribado_v2"`, 4 niveles, 22 hojas)

Igual que v1, salvo la rama `banda_sppb = indeterminate`:

```
banda_sppb = indeterminate → marcha_6m
        ├─ lenta         → B+            (hoja temprana: marcha > 7,5 s ya es criterio de riesgo de caídas)
        ├─ intermedia    → riesgo_caidas → si: C+ · no: C · indeterminate: C+
        ├─ normal        → riesgo_caidas → si: D · no: D · indeterminate: D
        └─ indeterminate → evaluacion_pendiente   (medir SPPB o marcha de 6 m)
```

**Ids de nodo:** únicos y legibles, construidos con el camino. Por ejemplo `sppb_4_6`, `sppb_4_6_riesgo_si`, `marcha_intermedia_riesgo_indet`. El formato exacto lo elige la implementación; M3 valida que sean únicos.

## Contenido textual (en español, trato de "usted", frases cortas: el usuario es una persona mayor)

### `Header` → `domain`
"Recomendación de un plan semanal de ejercicio para personas de 60 años o más, basada en el programa Vivifrail, para prevenir la fragilidad y el deterioro funcional. Es un apoyo preventivo exploratorio: no diagnostica ni reemplaza la evaluación de un profesional de la salud."

### Preguntas (`question`), como guía; se puede ajustar la redacción
- `contraindicacion`: "¿Tiene alguna condición de salud que su médico le haya indicado que le impide hacer ejercicio, o alguna de estas situaciones recientes: problemas del corazón, presión o azúcar descontrolada, trombosis o una fractura en el último mes?"
- `banda_sppb`: "¿Conoce su puntaje en la prueba SPPB (batería corta de desempeño físico, de 0 a 12 puntos)? Si lo sabe, ¿cuánto obtuvo?"
- `riesgo_caidas`: "En el último año, ¿se ha caído dos o más veces, o alguna caída necesitó atención médica? ¿Le han dicho que camina lento o tuvo un resultado alto en la prueba TUG (levantarse y caminar)?"
- `marcha_6m` (v2): "¿Sabe cuántos segundos tarda en caminar 6 metros a su paso habitual?"

### `value_hint` (uno por valor; `indeterminate` puede quedar sin hint)
- `contraindicacion`:
  - `si`: "Presenta al menos una contraindicación: infarto reciente o angina inestable; arritmia no controlada; estenosis aórtica severa; embolia o trombosis aguda reciente; hipertensión no controlada; insuficiencia cardíaca aguda o descompensada; diabetes no controlada; fractura en el último mes; u otra circunstancia que impida el ejercicio según su médico".
  - `no`: "No presenta ninguna de esas condiciones".
- `banda_sppb`:
  - `0-3`: "SPPB de 0 a 3 puntos".
  - `4-6`: "de 4 a 6".
  - `7-9`: "de 7 a 9".
  - `10-12`: "de 10 a 12".
- `riesgo_caidas`:
  - `si`: "Cumple al menos un criterio: 2 o más caídas en el último año, una caída que requirió atención médica, marcha de 6 m en más de 7,5 s (menos de 0,8 m/s), o TUG mayor a 20 s".
  - `no`: "No cumple ninguno de esos criterios".
- `marcha_6m`:
  - `lenta`: "Más de 7,5 segundos en 6 metros".
  - `intermedia`: "Entre 6 y 7,5 segundos".
  - `normal`: "Menos de 6 segundos".

### `description` de las hojas (de R4–R5 y `COMPONENTS_BY_PASSPORT`)

Marcar qué es **Vivifrail** y qué es **supuesto del prototipo**, como en RecomendAPI.

| Pasaporte | Componentes (Vivifrail) | Minutos por sesión (supuesto) |
|---|---|---|
| A | fuerza, equilibrio, flexibilidad | 30–45 |
| B / B+ | fuerza, equilibrio, marcha, flexibilidad | 45–60 |
| C / C+ / D | fuerza, equilibrio, marcha, aeróbico, flexibilidad | 45–60 |

- Todas las hojas con plan: "Hasta 5 sesiones por semana según disponibilidad (supuesto del prototipo)".
- Variante "+", o A/D con riesgo: "Riesgo de caídas: realizar los ejercicios con supervisión y apoyo seguro".
- Hojas `indeterminate` de riesgo: además, "El riesgo de caídas no pudo confirmarse; por precaución se aplica la versión con riesgo".
- `derivar_evaluacion_medica`: "Existe al menos una contraindicación: no se genera plan de ejercicio. Derivar a evaluación médica".
- `verificar_contraindicaciones`: "No se pudo confirmar la ausencia de contraindicaciones: confirmar con su médico antes de iniciar cualquier ejercicio. No se genera plan todavía".
- `evaluacion_pendiente`: v1: "Falta el puntaje SPPB: medirlo antes de asignar un pasaporte". v2: "Falta el SPPB y la velocidad de marcha: medir alguno de los dos antes de asignar un pasaporte".
- v2, hoja `lenta → B+`: indicar "Pasaporte estimado por velocidad de marcha (supuesto del prototipo); se sugiere medir el SPPB".

Comentario XML al inicio de cada archivo: versión, estrategia y aviso de que la correspondencia banda SPPB → letra "debe confirmarse con la Guía de prescripción oficial de Vivifrail" (igual que en el README de RecomendAPI).

## Configuración

- `.env.example`: `PMML_FILE=tree/vivifrail_sppb_v1.pmml` y una línea comentada con la v2.
- `config.py` **no cambia**: su valor por defecto sigue siendo el árbol original.

## Pruebas — `tests/test_vivifrail_trees.py` (sin LLM, stdlib `unittest`)

1. Ambos árboles cargan con `load_tree` sin errores. `summarize`: v1 3 niveles / 15 hojas; v2 4 niveles / 22 hojas.
2. `enumerate_paths()`: cada hoja es alcanzable y `traverse(answers)` sobre cada camino devuelve `completed` con ese mismo `score`.
3. **Seguridad (invariante):** en ambos árboles, todo camino con `contraindicacion = si` termina en `derivar_evaluacion_medica`, y ninguno con `contraindicacion != no` asigna una letra.
4. **Conservador (V1):** para todo camino con `riesgo_caidas = indeterminate`, la decisión es igual a la del mismo camino con `riesgo_caidas = si`. Verificarlo con `traverse` cambiando solo ese valor: es un contrafactual, anticipo de M7.
5. **Caso comparativo** `{contraindicacion: no, banda_sppb: indeterminate, marcha_6m: intermedia, riesgo_caidas: no}` → v1 `evaluacion_pendiente`; v2 `C`.
6. v2, `marcha_6m = lenta` → `B+` con un recorrido de 3 pasos (no pregunta por riesgo de caídas).
7. Completitud de metadatos: ambos árboles tienen `domain`; toda hoja tiene `description`; todo valor permitido distinto de `indeterminate` tiene `value_hint`.
8. Las 50 pruebas previas siguen pasando.

Ejecutar: `python -m unittest discover -s tests -v`

## Prueba manual con LLM (evidencia para M10, la hace el usuario)

1. `PMML_FILE=tree/vivifrail_sppb_v1.pmml python main.py` y luego con v2, respondiendo con texto libre el caso comparativo (por ejemplo: "no tengo problemas de salud", "no sé mi SPPB", "camino 6 metros en unos 7 segundos", "no me he caído").
2. Guardar las dos sesiones JSON. `results/sessions` está en `.gitignore`; en M10 se copiarán a `docs/evidencias/`.

## Atribución
Conocimiento propio: RecomendAPI y la propuesta en PDF, basados en Vivifrail. La idea de mostrar un mismo caso con resultados distintos entre versiones también aparece en RIOS y Torres. Los invariantes 3 y 4 son propios.

Commits sugeridos:
1. `feat(tree): add Vivifrail SPPB decision tree v1`: v1, `.env.example` y las pruebas de v1.
2. `feat(tree): add Vivifrail screening tree v2 with 6 m gait fallback`: v2, las pruebas de v2 y el caso comparativo.
