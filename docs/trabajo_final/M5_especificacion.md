# Especificación M5 — Hotfix: pendientes de las mejoras anteriores

Repo: `~/Escritorio/Universidad/tree_based_recommender`, rama `CICARELLI` (M6 hecho, commit `b2a95e2`).
**No hacer commits**: el usuario los hace. Al terminar cada punto, detenerse y proponer el mensaje de commit.

## Redefinición de M5 (decisión del usuario)

- M5 ya **no** es "inyección de dependencias". La inyección del LLM quedó hecha en el proyecto base y en M4.
- La inyección de la **entrada** (`InputProvider`) y todo lo de voz pasa a **M8**.
- M5 = **hotfix** de tres pendientes. Los puntos 2 y 3 se detectaron en la prueba manual de M6 con el LLM.

---

## Punto 1 — Título con el dominio original (`main.py`)

**Problema.** `main.py:109` imprime `"RECOMENDACIÓN ARQUITECTÓNICA"`. Con un árbol Vivifrail, la persona mayor ve un título de arquitectura de software. M4 no lo cubrió porque solo revisó los prompts.

**Cambios.**
- El título pasa a `"RECOMENDACIÓN"`.
- Prueba de regresión, en `tests/test_prompting.py` o en un archivo pequeño nuevo, igual a la que ya existe para los prompts: `main.py` y `components/*.py` no contienen `arquitect` ni `architecture` (sin distinguir mayúsculas).
  - Excepción: el **nombre del archivo** `architecture_tree.pmml` (valor por defecto de `config.py`) es legítimo. Ignorar la palabra cuando forma parte de ese nombre.

**No son restos; se dejan como están:**
- El valor por defecto `tree/architecture_tree.pmml` en `config.py`: mantiene el comportamiento base cuando no hay `.env`.
- `extender="architecture-recommender"` en las `Extension`: es el nombre de la convención del curso, y cambiarlo rompería la compatibilidad con el árbol original y con las ramas de los compañeros.
- Las pruebas que cargan el árbol original.

Commit sugerido: `fix(main): use a domain-neutral heading for the recommendation`

---

## Punto 2 — Mostrar también la respuesta indeterminada (`components/conversation.py`)

**Problema.** Viene del proyecto base. `collect_answer` imprime el bloque "Respuesta interpretada" solo cuando el estado es `determined`. Cuando la persona dice "no sé" (`indeterminate`) o se agotan las aclaraciones, no ve ninguna confirmación y pasa a la siguiente pregunta. Para una persona mayor resulta confuso. El valor y la evidencia sí quedan en el JSON.

**Atributo de calidad.** Usabilidad (la persona recibe respuesta a lo que dijo) y consistencia.

**Cambios.**
- En los **dos** caminos que devuelven `indeterminate` (`status == "indeterminate"` y el máximo de aclaraciones), mostrar el mismo bloque que en el caso determinado:
  ```
  Respuesta interpretada:
    Valor: no se pudo determinar
    Evidencia: <evidencia del LLM, o "Se alcanzó el máximo de aclaraciones">
  ```
- Para no repetir código, extraer un método pequeño, por ejemplo `_show_interpretation(value_label, evidence)`, que usen los tres caminos.
- Por consistencia, en los dos caminos indeterminados agregar también al historial la entrada `system` `"Respuesta normalizada: indeterminate. Evidencia: ..."`, como ya hace el caso determinado. Así el recomendador ve en la conversación lo mismo que el usuario.
- En el camino del máximo de aclaraciones, el mensaje actual "No fue posible determinar la respuesta." puede quedar como está o integrarse en el bloque, pero no debe aparecer dos veces.

**Pruebas.** Usar el LLM falso y `unittest.mock.patch("builtins.input")`, como en M4:
- Con LLM que devuelve `indeterminate`: la salida (capturada con `contextlib.redirect_stdout`) contiene "Respuesta interpretada" y la evidencia, y el historial contiene la entrada `system`.
- Con aclaraciones agotadas: el bloque aparece una sola vez.

Commit sugerido: `fix(interview): show the interpretation also when the answer is indeterminate`

---

## Punto 3 — Pregunta de caídas demasiado estricta (contenido PMML, ambos árboles)

**Problema.** En la prueba manual, la persona dijo que no se ha caído y que no le han dicho que camina lento, y aun así el resultado fue `riesgo_caidas = indeterminate` solo porque no se ha hecho la prueba TUG. La causa es `value_hint:no` = "No cumple ninguno de esos criterios", que el LLM leyó como "hay que descartar los 4 criterios". Efectos:
- Casi nadie conoce su TUG, así que casi todos recibirían la versión con riesgo y la pregunta pierde sentido.
- En v2 resulta contradictorio, porque la persona acaba de decir que camina 6 m en menos de 6 s.

**Decisión del usuario.** Volver a ser fiel a R3 de RecomendAPI, donde un criterio sin dato **no suma riesgo** (`if p.tug_s is not None and p.tug_s > TUG_HIGH_S`). El criterio conservador V1 se mantiene, pero `indeterminate` queda **solo** para cuando la persona no sabe si se ha caído.

**Cambios (solo PMML; ningún `.py`).** Aplicarlos en **todas las copias** del nodo de riesgo de caídas: hay 4 en v1 y 6 en v2, porque el nodo se repite bajo cada banda.

| Elemento | Hoy | Nuevo |
|---|---|---|
| `question` | "En el último año, ¿se ha caído dos o más veces, o alguna caída necesitó atención médica? ¿Le han dicho que camina lento o tuvo un resultado alto en la prueba TUG (levantarse y caminar)?" | Las caídas primero y la TUG condicional. Ejemplo: "En el último año, ¿se ha caído dos o más veces, o alguna caída necesitó atención médica? ¿Le han dicho que camina lento? Y si se ha hecho la prueba TUG (levantarse y caminar), ¿le salió alta?" |
| `value_hint:no` | "No cumple ninguno de esos criterios" | "No refiere ninguno de esos criterios. No haberse hecho la prueba TUG, o no conocer su resultado, no cuenta como criterio de riesgo" |
| `value_hint:indeterminate` | (no existe) | "No sabe o no recuerda si se ha caído en el último año" |
| `value_hint:si` | (sin cambio) | — |

- `rule_value_hints` (M4) acepta el hint de `indeterminate`, porque ese valor está en `allowed_values`. Verificar que el validador no da errores.
- La `description` de las hojas `indeterminate` de riesgo ("El riesgo de caídas no pudo confirmarse…") sigue siendo válida.
- Actualizar el comentario de versión al inicio de cada PMML, por ejemplo "rev. 2: TUG desconocido no cuenta como riesgo". La huella SHA-256 cambiará, y eso es justamente lo que permite distinguir las sesiones de antes y de después.

**Pruebas (en `tests/test_vivifrail_trees.py`).**
- **Consistencia de copias:** en cada árbol, todos los nodos con `input_field = riesgo_caidas` tienen la misma `question`, los mismos `allowed_values` y los mismos `value_hint`. Así se evita que una copia quede desactualizada. Conviene generalizarlo a "nodos con el mismo `input_field` comparten pregunta, valores y hints", pero **dentro de este archivo de pruebas del dominio**, no como regla del validador genérico.
- El `value_hint:no` menciona la TUG y existe `value_hint:indeterminate`.
- Todas las pruebas de M6 siguen pasando, porque las decisiones de cada camino no cambian: solo cambia el texto para el LLM.

**Evidencia para M10.** Repetir la prueba manual con la misma respuesta ("no me he caído, no sé lo de la TUG") y guardar la sesión de antes (`indeterminate`) y la de después (`no`). Es evidencia de la evolución del árbol a partir de la experimentación, como pide la sección 7.2 del README del profesor.

Commit sugerido: `fix(tree): do not treat an unknown TUG result as fall risk`
