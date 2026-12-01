# Plan: agente conversacional de patrones

> Documento guía del cambio de producto. Se actualiza en cada hito (sección 12,
> "Bitácora"). Las decisiones de fondo se copian a `DECISIONS.md` (D043+) cuando se
> implementan. Reemplaza la versión anterior de este archivo (plan de "documento v2 por
> componentes"); de esa versión se conserva la idea central y se descarta el modelo de
> documento nuevo (ver 1.2).

## 0. Qué queremos

Hoy: wizard de 4 pasos (foto → confirmar atributos → medidas → resultado) y un PDF fijo.

Queremos: un **chat con un agente** al lado de una **vista previa del documento final**.

1. La usuaria sube una o varias fotos al chat.
2. El agente interpreta (extractor existente), arma el patrón (motor + simulador) y
   muestra el documento en la vista previa. Pregunta solo lo que falte de verdad.
3. La usuaria pide cambios en lenguaje natural: "agregá el gráfico del canesú", "ese
   gráfico ponelo en blanco y negro", "explicá las disminuciones más simple", "quiero un
   estilo más minimalista", "pasalo a talle L", "sacá la ficha técnica".
4. El agente aplica cada cambio, la vista previa se actualiza, y cada turno se puede
   deshacer.
5. Cuando le gusta, descarga el PDF: elige idioma y si quiere **todos los talles en un
   solo documento** o **un PDF por talle** (o solo algunos).

La regla del proyecto se extiende, no se rompe:

> **La IA interpreta; el código calcula; el agente edita la presentación.**

El agente nunca escribe un número del patrón. Edita una **receta de presentación**
(qué secciones, en qué orden, qué gráficos y en qué variante, qué estilo, qué tono) y
los **parámetros** del patrón (talle, hilo, holgura…), que vuelven a pasar por el motor
y el simulador. El documento es siempre una función pura:

```
documento = render(motor(spec, params) ✔ simulado, receta, idioma, talles)
```

---

## 1. Decisiones

### 1.1 Decisiones de este plan

| # | Tema | Decisión | Por qué / alternativa descartada |
|---|---|---|---|
| A | Qué edita el agente | Una **receta** chica y cerrada (Pydantic, `extra="forbid"`) + los params del patrón. No un documento nuevo por componentes. | El plan anterior proponía un `PatternDoc` con ~20 tipos de componente, páginas, columnas, builders y validador propios. Es mucho código nuevo para lo que el usuario realmente pide (orden, gráficos, tono, estilo). La receta cubre eso y `build_document` sigue siendo la única fuente del contenido. |
| B | Render | **Un solo render HTML+CSS**: la vista previa es ese HTML en un iframe y el PDF es ese mismo HTML impreso con **WeasyPrint** (ya permitido en el stack). | Lo que la usuaria aprueba en la vista previa tiene que ser exactamente lo que descarga. Dos renders (HTML para la web + ReportLab para el PDF) se desincronizan. Además "otro estilo" pasa a ser CSS (temas), los SVG se incrustan nativos (se acaba el problema de svglib) y la tipografía mejora. Se valida con un spike (H0); plan B: Chromium headless (`playwright` ya es dependencia de dev). ReportLab queda como legacy hasta la paridad. |
| C | Unidad de cambio | **Un turno = una transacción = una versión.** Undo/redo por turno. Si al final del turno algo no valida, no se aplica nada. | Igual que el plan anterior; es lo que da confianza a una usuaria no técnica. |
| D | Prosa | El agente puede pedir **reescrituras de texto por sección** (tono, nivel de detalle, explicaciones extra). Las hace el redactor existente (`ai/writer.py`) y se validan con `allowed_numbers`/`unknown_numbers` + la secuencia exacta de números contra el texto determinista. Si no valida: se descarta y queda el texto determinista. | Es lo que pide el usuario ("que las explicaciones sean distintas") y la validación ya existe y está testeada. |
| E | Tonos deterministas primero | Antes de usar IA para la prosa, la receta ofrece tonos deterministas: `abreviado` (actual), `desarrollado` (sin abreviaturas, frases completas) y `principiante` (desarrollado + mini-explicaciones de técnica desde i18n). | Cubre el 80 % de "explicalo distinto" sin costo ni riesgo, y funciona sin clave de IA. |
| F | Talles en la descarga | Campo `talles` de la receta: `todos` (formato `a (b, c)` actual, con talle resaltado) o una lista. Al descargar: un PDF con todos, o un ZIP con un PDF por talle elegido. | Ya existe `project_to_size` (multitalle → un talle) y está testeado; no hay que tocar el motor. |
| G | Idiomas en la descarga | El idioma es parámetro del render, no de la receta. Las reescrituras de prosa se guardan **por idioma**; en un idioma sin reescritura se usa el texto determinista (y el agente ofrece reescribirla). | Nunca se traduce un número; el motor ya regenera por idioma (`_in_language`). |
| H | Gráficos | El agente elige de un **catálogo derivado del patrón** (`chart_catalog(patterns)`): qué gráficos existen y qué variantes tiene cada uno. Mostrar/ocultar, variante, posición. Nada de geometría. | Agregar un tipo de gráfico nuevo sigue siendo trabajo de motor/render; cuando existe, aparece solo en el catálogo. |
| I | Pedidos que no se pueden | Si la usuaria pide algo fuera del catálogo ("un gráfico de crochet con símbolos para este pullover") o reporta un error de contenido ("este gráfico está mal"), el agente **lo dice claramente**, ofrece lo más cercano y lo registra con `registrar_pedido` (tabla `pedidos`). | Honestidad + backlog real de producto. Un agente que "corrige" un gráfico mal calculado sin poder tocar el motor sería mentira. |
| J | Tool calling | Tools nativas si el sondeo (`ai/probe.py`) dice `tools=true`; si no, **plan B**: el modelo devuelve un JSON `{"acciones": [...]}` validado con el mismo esquema. Mismo ejecutor para ambos. | DeepSeek Flash es barato pero poco fiable: la fiabilidad viene del esquema cerrado, la validación y el ciclo de reparación (máx. 2), como en el extractor. |
| K | Sin streaming en v1 | `POST /agente` devuelve el turno completo; la web muestra "trabajando…" y la lista de acciones al terminar. | El modelo es rápido. SSE cuando un turno tarde más de ~5 s medido. |
| L | Wizard | Se retira cuando el workspace cubra el flujo completo (H6). Hasta entonces convive en `/`, el workspace en `/taller`. | Comparar lado a lado antes de tirar lo que funciona. |

### 1.2 Qué se conserva del plan anterior

- El principio "el agente compone, no calcula" y que ninguna tool acepta números del patrón.
- Transacción por turno, undo/redo, rollback si el validador falla.
- Fallback sin tool calling y `FAKE_AI` con guiones para testear el loop sin red.
- Registro de variantes de gráfico (simplificado: es el catálogo de H).

Qué se descarta y por qué: el `PatternDoc` por componentes, `columns`/`spacer`/`divider`,
`ChartSpec` con `data_hash`, el validador de procedencia y los 6 módulos nuevos de
`engine/`. Con la receta el contenido numérico **nunca sale** de `build_document`, así
que no hay procedencia que verificar: no hay otro camino para que un número entre al
documento salvo la prosa reescrita, que ya se valida.

---

## 2. Arquitectura

```
fotos ─▶ /analyze (extractor existente) ─▶ GarmentSpec + confianza
                                              │
chat ─▶ AGENTE (tools cerradas) ──────────────┤
          │            │                      ▼
          │            │           params ─▶ MOTOR + SIMULADOR (generate_size_set)
          │            │                      │  patrones verificados por talle
          │            ▼                      ▼
          │        RECETA ──────────▶ build_document(patterns, receta) ─▶ bloques
          │     (+ prosa validada)                                       │
          │                                                              ▼
          │                                        render/html.py  (HTML + CSS del tema)
          │                                          │                    │
          └──── versión N (undo/redo) ◀──────── vista previa (iframe)   PDF (WeasyPrint)
```

Módulos nuevos (pocos, a propósito):

| Módulo | Qué hace |
|---|---|
| `engine/recipe.py` | `Receta` (Pydantic) + valores por defecto por familia. Pura. |
| `engine/document.py` (modificado) | `build_document(..., receta)`: orden, secciones ocultas, gráficos y tono salen de la receta. Sin receta = comportamiento actual. |
| `engine/charts_catalog.py` | `chart_catalog(patterns) -> list[ChartOption]` con id estable y variantes disponibles. |
| `render/html.py` + `render/themes/*.css` | Documento → HTML. PDF = WeasyPrint sobre ese HTML. |
| `ai/agent.py` + `ai/agent_tools.py` + `ai/prompts/agent_v1.py` | Loop, tools, transacción, plan B JSON. |
| `api/projects.py` | Proyectos, turnos de chat, vista previa, descarga, undo/redo. |
| `web/app/taller/page.tsx` | Chat + vista previa (mobile: dos pestañas). |

---

## 3. La receta

`engine/recipe.py` (borrador; los nombres finales se fijan en H1):

```python
class Seccion(StrEnum):           # las 14 secciones actuales de build_document
    PORTADA = "portada"; FICHA = "ficha"; MATERIALES = "materiales"; MUESTRA = "muestra"
    MEDIDAS = "medidas"; ESQUEMA = "esquema"; GRAFICOS = "graficos"; ABREVIATURAS = "abreviaturas"
    NOTAS = "notas"; INSTRUCCIONES = "instrucciones"; TERMINACION = "terminacion"
    # … el resto se completa leyendo build_document en H1

OBLIGATORIAS = {Seccion.MATERIALES, Seccion.MUESTRA, Seccion.INSTRUCCIONES, Seccion.ABREVIATURAS}

class GraficoElegido(BaseModel):
    id: str                          # id del catálogo, p. ej. "canesu-completo", "guarda-2"
    variante: str                    # debe existir en el catálogo para ese id
    visible: bool = True

class Estilo(BaseModel):
    tema: Literal["clasico", "minimal", "calido", "editorial"] = "clasico"
    acento: str | None = None        # #rrggbb; validado; contraste AA chequeado en render
    tipografia: Literal["serif", "sans", "redondeada"] = "sans"
    densidad: Literal["aireada", "normal", "compacta"] = "normal"
    imprimir_bn: bool = False        # gráficos de color con letras/tramas
    papel: Literal["A4", "Letter"] = "A4"

class Receta(BaseModel, extra="forbid"):
    orden: list[Seccion]             # permutación de las secciones disponibles
    ocultas: set[Seccion] = set()    # nunca incluye OBLIGATORIAS
    graficos: list[GraficoElegido] = []
    tono: Literal["abreviado", "desarrollado", "principiante"] = "abreviado"
    talles: Literal["todos"] | list[str] = "todos"
    resaltar: str | None = None
    estilo: Estilo = Estilo()
    titulo: str | None = None        # texto libre corto; se valida sin números del patrón
    disenadora: str = ""
    fotos_portada: list[str] = []    # ids de imágenes ya subidas
    prosa: dict[str, dict[str, str]] = {}   # idioma -> clave de sección/paso -> texto validado
```

Reglas (`validar_receta(receta, patterns, catalogo) -> list[Problema]`):

- `orden` es permutación exacta; `ocultas` no toca obligatorias.
- Cada `GraficoElegido` existe en el catálogo con esa variante.
- `talles` ⊆ talles generados; `resaltar` ∈ `talles`.
- Cada texto de `prosa` pasa la validación de números contra el texto determinista de
  esa misma clave **en ese idioma y con los params actuales**. Si cambian los params y
  una reescritura deja de validar, se descarta y el agente lo avisa ("volví al texto
  original de las mangas porque cambió el talle").
- `titulo` sin números que no estén en `allowed_numbers`.

Lo que **no** está en la receta: puntos, vueltas, medidas, metraje, celdas de gráfico,
HTML o CSS libre. El color de acento es el único valor libre y es solo estético.

---

## 4. Render único (HTML → vista previa y PDF)

- `render/html.py::render_html(document, receta, lang) -> str`: recorre los mismos
  `Block` que hoy recorre `render/pdf.py` y emite HTML semántico. Los gráficos son los
  SVG que ya generan `render/*.py`, incrustados inline.
- Temas = archivos CSS con variables (`--acento`, `--tipo`, `--densidad`) + reglas
  `@page` (márgenes, numeración, pie con título y diseñadora). Agregar un estilo = un CSS.
- `render/pdf_html.py::render_pdf(html) -> bytes` con WeasyPrint.
- La vista previa del front es un `<iframe srcdoc>` (o `src=/proyectos/{id}/vista`)
  con el CSS de pantalla del tema; muestra páginas A4/Letter simuladas para que se vea
  igual que el PDF.
- Tests: el HTML es XML bien formado; cada sección visible de la receta aparece en el
  orden pedido; el PDF abre y tiene ≥ 1 página por sección grande; **paridad de
  contenido** con el PDF ReportLab actual (mismo texto por sección para 6 familias:
  raglán con canesú jacquard, cárdigan, gorro, granny, amigurumi, manta de hogar).

**Spike H0 (antes de todo lo demás):** instalar WeasyPrint (en macOS necesita `pango`
por Homebrew; en Docker, paquetes apt), renderizar el PDF del demo raglán con un tema y
el gráfico del canesú, y medir tiempo. Criterio: < 2 s por PDF de 10 páginas y SVG
fieles. Si falla → Chromium headless (`page.pdf()`), y se registra en `DECISIONS.md`.

---

## 5. El agente

### 5.1 Tools (todas con esquema cerrado; ninguna acepta números del patrón)

**Leer**

| Tool | Devuelve |
|---|---|
| `ver_documento` | Resumen en texto: prenda, talles, idioma, secciones en orden (visibles/ocultas), gráficos con variante, tono, estilo, avisos del motor. |
| `ver_catalogo_graficos` | Gráficos disponibles para este patrón y sus variantes, con una línea de qué muestra cada una. |
| `ver_seccion` | Texto determinista (y reescritura vigente, si hay) de una sección. |

**Editar la presentación** (mutan la receta)

| Tool | Args |
|---|---|
| `ordenar_secciones` | `orden: list[Seccion]` |
| `mostrar_ocultar` | `seccion`, `visible` |
| `elegir_grafico` | `id`, `variante?`, `visible?`, `despues_de?` |
| `cambiar_tono` | `tono` |
| `cambiar_estilo` | parche de `Estilo` |
| `editar_portada` | `titulo?`, `disenadora?`, `fotos?` |
| `reescribir_texto` | `clave`, `instruccion` (p. ej. "más simple, explicando qué es un aumento invisible"). Llama al redactor, valida; si no valida tras 2 reparaciones, devuelve error y no cambia nada. |
| `restaurar_texto` | `clave` (vuelve al determinista) |

**Editar el patrón** (vuelven a correr motor + simulador)

| Tool | Args |
|---|---|
| `cambiar_parametros` | parche cerrado de `PatternParams` (talle, peso de hilo, densidad medida, holgura, unidades, medidas del cuerpo/dimensiones). Son **datos de la usuaria**, no números inventados por la IA: el agente solo los pasa si la usuaria los dijo en el chat (el prompt lo exige y el test de evals lo comprueba). |
| `cambiar_prenda` | parche cerrado de `GarmentSpec` (construcción, escote, técnica, motivo…), para correcciones de lo que interpretó de la foto. |

**Otros**

| Tool | Args |
|---|---|
| `registrar_pedido` | `tipo` (`grafico_faltante`, `error_contenido`, `estilo`, `otro`), `descripcion` |
| `deshacer` / `rehacer` | — |

La descarga **no** es una tool: es un botón (la usuaria elige idioma y talles). El
agente puede sugerirla, no ejecutarla.

### 5.2 Turno

`ai/agent.py::turno(proyecto, mensaje) -> ResultadoTurno`:

1. Prompt de sistema (`ai/prompts/agent_v1.py`): reglas, `ver_documento` ya resuelto,
   catálogo de gráficos, lista de lo que no puede hacer y por qué.
2. Modelo con tools (o plan B JSON). Máx. **8 llamadas** de tool por turno.
3. Cada tool corre sobre una **copia** de `(spec, params, receta)`. Errores de
   validación vuelven al modelo como resultado de tool (puede corregir, máx. 2 veces).
4. Al cerrar: `validar_receta` + simulador OK para todos los talles. Si algo falla,
   rollback completo y el mensaje dice qué no se pudo.
5. Persiste versión N+1 y devuelve: mensaje, acciones (traza legible para la UI:
   "Agregué el gráfico completo del canesú", "Cambié el tono a principiante"), versión,
   avisos, costo/tokens.
6. Timeout, reintentos, caché y `UsageLog` del cliente existente. `FAKE_AI=1` usa
   `FakeAgent` con guiones (mensaje → acciones) para tests y demo.

### 5.3 Primer turno (fotos)

1. La usuaria adjunta fotos → `/analyze` (extractor con votación, sin cambios).
2. Se crea el proyecto con spec extraído + params por defecto de la familia + receta
   por defecto, y se genera el documento **sin preguntar** si la confianza es suficiente.
3. El agente resume en 2–3 líneas lo que vio y lo que asumió ("Lo armé en talle M con
   lana DK; si tu lana es otra o tenés tu muestra, decímelo"), y marca las dudas de baja
   confianza como preguntas concretas.
4. Si el extractor no reconoce la pieza: lo dice y pregunta qué es (no inventa).

---

## 6. Descarga: idiomas y talles

Diálogo de descarga en la web (no del agente):

- **Idioma:** es, en, fr, de, it (los del motor). Si hay reescrituras de prosa solo en
  otro idioma, aviso: "las explicaciones personalizadas están en español; en inglés va
  el texto estándar" + botón "pedirle al agente que las traduzca".
- **Talles:** "todos en un documento" (por defecto, con el resaltado elegido) · "un PDF
  por talle" (ZIP) · "solo estos talles" (multiselección → un documento con esos).
- `GET /proyectos/{id}/pdf?lang=en&talles=todos|M,L&modo=uno|por_talle` → PDF o ZIP.
  Antes de renderizar: re-simula y valida la receta; si algo no cierra, 422 con el
  problema concreto (nunca se entrega un PDF inválido).

---

## 7. API y persistencia

SQLite (`api/storage.py`, ya existente). Tablas nuevas:

```sql
proyectos(id TEXT PRIMARY KEY, version_actual INTEGER, creado TEXT, actualizado TEXT);
versiones(proyecto_id TEXT, version INTEGER, spec_json TEXT, params_json TEXT,
          receta_json TEXT, creado TEXT, PRIMARY KEY(proyecto_id, version));
mensajes(proyecto_id TEXT, n INTEGER, rol TEXT, texto TEXT, acciones_json TEXT,
         version INTEGER, creado TEXT, PRIMARY KEY(proyecto_id, n));
pedidos(id INTEGER PRIMARY KEY, proyecto_id TEXT, tipo TEXT, descripcion TEXT, creado TEXT);
```

Los patrones no se guardan: se regeneran desde `(spec, params)` (el motor es
determinista y rápido), con caché en memoria por hash. Undo = mover `version_actual`;
una edición después de un undo descarta las versiones "rehacer".

| Método | Ruta | Qué hace |
|---|---|---|
| POST | `/proyectos` | `{image_ids}` o `{spec, params}` → proyecto + primer mensaje del agente |
| POST | `/proyectos/{id}/mensajes` | `{texto, image_ids?}` → turno del agente |
| GET | `/proyectos/{id}` | versión actual, receta, historial de chat |
| GET | `/proyectos/{id}/vista` | HTML de la vista previa (`?lang=`) |
| GET | `/proyectos/{id}/pdf` | descarga (ver 6) |
| POST | `/proyectos/{id}/deshacer` · `/rehacer` | cambia de versión |

Endpoints actuales (`/analyze`, `/pattern`, …) se mantienen; `/analyze` se reutiliza
tal cual para las fotos. Rate limit existente + límite de turnos por proyecto/IP.

---

## 8. Web

`web/app/taller/page.tsx` + componentes al lado (sin carpeta de 8 archivos de entrada;
se parte cuando duela):

- **Escritorio:** chat a la izquierda (~40 %), vista previa a la derecha.
- **Celular:** dos pestañas "Chat" / "Documento"; tras cada turno con cambios, un aviso
  "Ver cambios" lleva a la pestaña del documento.
- Chat: mensajes, adjuntar fotos (cámara/galería con `<input type="file" accept="image/*"
  capture>`), lista de acciones aplicadas por turno, botón deshacer por turno.
- Sugerencias rápidas (chips) según el estado: "Agregar gráfico del canesú", "Explicar
  más simple", "Cambiar talle", "Otro estilo".
- Vista previa: iframe del HTML; se recarga por versión.
- Botón "Descargar" → diálogo de idioma/talles (sección 6).
- Accesibilidad: `aria-live` para las respuestas del agente, foco visible, teclado,
  contraste. i18n de la interfaz con `web/lib/i18n.ts`.

---

## 9. Calidad y verificación

- **Tests de receta** (pytest + hypothesis): cualquier receta válida produce HTML bien
  formado y PDF; ninguna receta puede ocultar una sección obligatoria; `talles`
  proyecta exactamente (reutiliza `tests/test_multisize.py`).
- **Paridad:** receta por defecto ⇒ mismo contenido que el PDF actual (6 familias).
- **Tools:** cada tool con caso válido e inválido; transacción revierte todo el turno.
- **Evals del agente** (`evals/agente/*.yaml`, `make eval-agente`): conversaciones
  guionadas. Con `FAKE_AI=1` prueban el ejecutor; con clave real miden al modelo:
  tool correcta elegida, sin números inventados en params (el número del parámetro tiene
  que aparecer en el mensaje de la usuaria), rechazo honesto de pedidos imposibles,
  intento de inyectar números en la prosa bloqueado.
  Casos mínimos: agregar gráfico, cambiar variante a B/N, mover sección, ocultar
  obligatoria (debe negarse), cambiar tono, reescribir una sección, cambiar talle,
  "el gráfico está mal" (debe registrar pedido, no fingir que lo arregló), cambiar
  estilo, deshacer.
- **Definición de terminado** por hito: la de `AGENTS.md` (tests, ruff, mypy estricto en
  `engine/`, `PROGRESS.md`/`DECISIONS.md`, commit) + `cd web && npm run build` cuando se
  toque la web.

---

## 10. Hitos

Cada hito es usable y deja todo verde. Orden pensado para tener algo que probar con
Marcela lo antes posible (después de H3 ya se puede usar por API; después de H5, en
la web).

### H0 — Spike de render HTML → PDF
- WeasyPrint + pango; demo raglán con canesú → HTML → PDF; medir tiempo y fidelidad.
- Decisión registrada en `DECISIONS.md` (WeasyPrint o Chromium).

### H1 — Receta + render HTML + PDF nuevo
- `engine/recipe.py`, `engine/charts_catalog.py`, `build_document(..., receta)`.
- `render/html.py`, 2 temas (`clasico`, `minimal`), `render_pdf`.
- Tonos `abreviado` (actual) y `desarrollado`. `principiante` puede quedar para H4.
- Tests de receta, paridad, catálogo.

### H2 — Proyectos, versiones y descarga (sin IA)
- Tablas, `api/projects.py`, undo/redo, `/vista`, `/pdf` con idiomas y talles (PDF/ZIP).
- Las ediciones se pueden aplicar por un endpoint de prueba `POST /proyectos/{id}/acciones`
  (lista de acciones de tool) → sirve para tests y para el `FakeAgent`.

### H3 — Agente
- `ai/agent_tools.py` (ejecutor + esquemas), `ai/agent.py` (loop, transacción, plan B),
  `ai/prompts/agent_v1.py`, `FakeAgent`, `POST /proyectos/{id}/mensajes`.
- `evals/agente/` + `make eval-agente`. Correr con IA real si hay clave y anotar
  resultados en `PROGRESS.md`.

### H4 — Prosa
- `reescribir_texto`/`restaurar_texto` sobre `ai/writer.py`; prosa por idioma;
  descarte automático al cambiar params; tono `principiante` con textos de i18n.

### H5 — Workspace web
- `/taller`: chat + vista previa + descarga, mobile-first. Primer turno con fotos.
- Prueba manual del flujo completo con `FAKE_AI=1` y luego con IA real.

### H6 — Cierre
- Temas `calido` y `editorial`; chips de sugerencias; `pedidos` visibles en un
  `GET /pedidos` simple para revisar el backlog.
- `/` pasa a ser el taller; se borra el wizard (`web/app/page.tsx`, 2000+ líneas) y el
  render ReportLab si la paridad está probada.
- `HANDOFF.md`, `docs/uso.md`, `README.md` actualizados.

### Después (backlog guiado por `pedidos`)
Variantes de gráfico nuevas (jacquard con letras para B/N si no entró en H1, símbolos
de crochet, canesú continuo), streaming del agente, cuentas de usuaria.

---

## 11. Riesgos y preguntas abiertas

| Riesgo | Mitigación |
|---|---|
| WeasyPrint no instala o renderiza mal los SVG | Spike H0 antes de todo; plan B Chromium. |
| DeepSeek Flash elige mal las tools | Pocas tools, nombres claros en español, `ver_documento` precargado, ciclo de reparación, evals con IA real; plan B JSON. |
| El agente inventa un número en `cambiar_parametros` | Prompt + chequeo en el ejecutor: todo número del parche tiene que aparecer en algún mensaje de la usuaria; si no, se rechaza y el agente pregunta. |
| La usuaria pide arreglar un gráfico mal calculado | El agente no puede: lo dice y registra el pedido (decisión I). |
| Reescrituras que se vuelven inválidas al cambiar params | Se revalidan en cada render; se descartan con aviso. |
| Vista previa ≠ PDF | Un solo HTML para ambos (decisión B). |
| Costo por turno | Contexto chico (resumen en texto, no IR), caché del cliente, tope de tools por turno, `UsageLog`. |

Preguntas para Leo (no bloquean H0–H3):

1. ~~¿Por defecto, todos los talles o solo mi talle?~~ **Resuelto (Leo, 2026-12-01):** todos
   por defecto; la usuaria marca lo que necesita en *Descargar*. Ya es así (`Receta.talles="todos"`).
2. ~~¿Cuentas / proyectos entre dispositivos?~~ **Resuelto (Leo, 2026-12-01):** no hace falta
   ahora. En el futuro la persistencia pasará a PostgreSQL; hoy SQLite (`api/storage.py`).
3. Temas: ¿hay alguna referencia visual de PDFs que les gusten (diseñadoras, editoriales)?

---

## 11b. Pospuesto (no perder de vista)

Todo lo que se recortó o se dejó para después, con el hito donde debe volver. Al
cerrar un hito, revisar esta tabla: nada sale de acá sin decidirlo (hecho, o
descartado con motivo).

| Qué | Por qué se pospuso | Vuelve en |
|---|---|---|
| ~~Tonos `desarrollado` y `principiante`~~ | ✔ hecho en H4, pero con IA validada (no por sustitución determinista): D047 | — |
| ~~Prosa reescrita por IA y su validación~~ | ✔ hecho en H4 (D047) | — |
| Variantes de gráfico en la receta (guardas con letras para B/N, crochet símbolos/texto, esquema por piezas, canesú continuo) | No existe un renderer que las dibuje; no se inventan opciones | Backlog guiado por `pedidos`; canesú continuo requiere decisión de Leo (D041) |
| Poder *agregar* un gráfico (hoy solo se oculta uno existente) | Todos los gráficos que el motor genera ya aparecen por defecto | Junto con las variantes |
| `fotos_portada` en la receta | Las fotos viajan aparte del documento en H2; se resuelve con el chat | H5 |
| Crear proyecto desde fotos | Decidido: la web orquesta `/analyze` → `POST /proyectos` y muestra un primer mensaje determinista (lo visto + lo asumido) | H5 |
| El agente no convierte unidades (si la persona da pulgadas, se rechaza el número) | Convertir sería un número que no escribió ella; hace falta una acción explícita de unidades | Después de H5, si aparece en el uso real |
| Probar el agente con fotos en el chat (adjuntos) | Solo texto por ahora | H5 |
| Borrar el PDF de ReportLab y `/pattern*` (el wizard ya salió de `main`) | Siguen testeados; no estorban al taller | Cuando Marcela apruebe el taller |
| Verificar el build de Docker con pango | Docker apagado en esta máquina; el Dockerfile ya instala pango | Antes de desplegar |
| Test previo roto: pasamontañas + punto tunecino (`tests/test_accessories_styles.py::test_base_stitch_and_weight_always_simulate`) | Ajeno al plan; falla en `main` sin cambios | Aparte, cuando se pueda |
| La prosa reescrita no llega a las descargas con otros talles (ZIP por talle, o `elegir_talles`): el texto de un solo talle es otro texto y la clave no coincide | Reescribir por talle multiplica llamadas y costo; hoy esas descargas salen con el texto estándar | H5/H6: decidir si hace falta |
| Costo de reescribir "todas" las instrucciones (~50 000 tokens con deepseek flash) | Aceptable por ahora; el caché del cliente evita repetir | Medir con uso real |
| Regla 4 del prompt ("hacé solo lo pedido"): pedidos vagos se interpretan | Se ve en la lista de acciones y se deshace | Si molesta en el uso real |
| Streaming del turno del agente | Medir primero si un turno tarda más de ~5 s | Después de H5 |
| Fondo de portada a sangre (hoja entera), que el agente "vea" las fotos, fuente redondeada embebida | La portada actual cumple; requiere `@page :first` sin márgenes / modelo con visión / empaquetar fuentes | Según uso real |
| Cuentas de usuaria / proyectos entre dispositivos; migrar `ProjectStore` de SQLite a PostgreSQL | Decidido por Leo: no ahora, PostgreSQL más adelante. `ProjectStore` es la única puerta de acceso, así que el cambio queda acotado | Sin fecha |
| Chips de sugerencias, tipografía redondeada, adjuntar fotos en medio del chat, textos del taller en otros idiomas | No hacían falta para validar el flujo | Según uso real |

## 12. Bitácora

Estado por hito. Se actualiza al cerrar cada uno (fecha, commit, verificación).

| Hito | Estado | Notas |
|---|---|---|
| H0 | **hecho 2026-12-01** | WeasyPrint 70: 0,32 s/10 págs, SVG del canesú fiel. D043. Falta probar el build de Docker. Suite: 4628 ok, 1 falla previa (`tests/test_home.py::test_every_home_piece_simulates`, falla también en HEAD limpio; no tocada). |
| H1 | **hecho 2026-12-01** | `engine/recipe.py` (receta, validación, catálogo de gráficos, `componer`), `render/html.py` + temas `clasico`/`minimal`, PDF con WeasyPrint. Paridad: receta por defecto = mismo documento en 6 ejemplos + canesú. Recortes respecto del plan: ver "Ajustes de H1" abajo. Corregido de paso el solapamiento de textos en las guardas (`render/colorwork.py`). |
| H2 | **hecho 2026-12-01** | `engine/proyecto.py` (estado, 9 acciones cerradas, transacción, patrones verificados), `api/proyectos.py` y tablas `proyectos`/`versiones`; vista HTML, PDF por idioma y talles (uno o ZIP por talle), deshacer/rehacer. 5 idiomas × 6 familias probados. Detalle en "Ajustes de H2". |
| H3 | **hecho 2026-12-01** | `ai/agent.py` (+ `agent_basic.py`, `prompts/agent_v1.py`), `POST/GET /proyectos/{id}/mensajes`, tablas `mensajes` y `pedidos`, `make eval-agente`. **Con deepseek-v4.1-flash-fast (Refuseless): 15/15 casos, todos al primer intento, ~27 000 tokens.** Ver "Ajustes de H3". |
| H4 | **hecho 2026-12-01** | `engine/prosa.py`, `ai/prose.py`, acciones `reescribir_texto`/`aplicar_prosa`/`restaurar_texto`, campos `tono` y `prosa` de la receta. Con deepseek-v4.1-flash-fast: **19/19 casos** (4 nuevos de texto), reescritura del canesú con todas las cifras conservadas. Ver "Ajustes de H4". |
| H5 | **hecho 2026-12-01** | `web/app/taller/page.tsx` + funciones en `web/lib/api.ts`: fotos → `/analyze` → `POST /proyectos` → primer mensaje determinista; chat, vista previa en iframe (`src` al `/vista`), deshacer/rehacer, descarga (idioma, talles, formato, papel); pestañas Chat/Vista en móvil. Probado en el navegador con IA real (taller de punta a punta). Ver "Ajustes de H5". |
| H6 | **hecho 2026-12-01** (con recortes) | Temas `calido` y `editorial`; `GET /pedidos` con `ADMIN_TOKEN`; `/` = taller y wizard retirado (rama `version-vieja-wizard`); docs y HANDOFF. **No hecho:** borrar ReportLab/`/pattern*` (siguen testeados, sin uso en la web), build de Docker (Docker apagado en esta máquina; el Dockerfile ya instala pango), chips de sugerencias, tipografía redondeada. D048. |

### Ajustes de H1 (lo que cambió respecto de las secciones 3 y 4)

- **Receta más chica:** `orden` es una preferencia (lo ausente se ignora, lo que falta
  va al final), `ocultas`, `graficos_ocultos` (ids del catálogo), `esquema`
  (auto/letras/valores), `talles`, `resaltar`, `estilo`, `titulo` (sin dígitos),
  `disenadora`. Sin `prosa` ni `fotos_portada` todavía (H4/H5: las fotos viajan aparte).
- **Tono:** solo `abreviado` por ahora. `desarrollado`/`principiante` pasan a H4: expandir
  el glosario por sustitución da frases torpes y depende del idioma.
- **Variantes de gráfico:** no hay `variante` en la receta hasta que exista un renderer
  que la dibuje (p. ej. guardas con letras para B/N). El catálogo ya expone ids estables
  (`canesu-completo`, `guarda-N`, `puntos-N`, `aumentos-X`).
- **Catálogo** vive en `engine/recipe.py` (no en un módulo aparte). Temas: solo
  `clasico` y `minimal`; `calido`/`editorial` en H6. Tipografías: `serif`/`sans`.
- **Cómo se aplica:** `componer(patterns, receta)` arma el documento actual y luego
  agrupa los bloques por encabezado (`Block.label` = clave i18n) para reordenar/ocultar;
  el contenido numérico nunca se toca.
- **macOS:** `uv run` descarta `DYLD_*`; `render_pdf` fija la ruta de Homebrew dentro del
  proceso (ver D043).
- **Fallo previo ajeno:** `tests/test_accessories_styles.py::test_base_stitch_and_weight_always_simulate`
  (pasamontañas + punto tunecino) falla también sin estos cambios.

### Ajustes de H2

- Las rutas y acciones están en español (`/proyectos`, `/acciones`, `deshacer`…).
  `POST /acciones` no es solo de prueba: es el ejecutor que usará el agente en H3
  (cada tool será una de estas acciones).
- `cambiar_parametros` y `cambiar_prenda` aceptan cualquier campo de `PatternParams` /
  `GarmentSpec` (validado por Pydantic, campos desconocidos rechazados). En H3 el agente
  solo podrá pasar números que la persona haya escrito en el chat (se chequea ahí).
- Historial lineal de 50 versiones por proyecto; editar después de deshacer descarta lo
  que había para rehacer.
- La vista previa va con CSP `sandbox` y sin scripts; la web la mostrará con `srcdoc`
  (no hace falta tocar `X-Frame-Options`).
- Postergado (ya en la tabla de pospuestos): `image_ids` al crear, `mensajes`, `pedidos`,
  fotos en la portada.

### Ajustes de H3

- **Sin tool calling nativo (cambia la decisión J):** cada turno es UN JSON
  `{mensaje, acciones, pedidos}` validado con Pydantic (las acciones son la unión cerrada
  de `engine/proyecto.py`), hasta 2 reparaciones devolviendo el error al modelo. Un solo
  camino de código, una llamada por turno, y el estado completo va en el prompt, así que
  no hacen falta herramientas de lectura. Si algún día hace falta un loop multi-paso, se
  agrega encima.
- **Guardas de números:** (1) un parche de `cambiar_parametros`/`cambiar_prenda` solo
  puede llevar números que la persona escribió en el chat; (2) el `mensaje` no puede traer
  números que no estén en la conversación ni en el estado. Si no valida: reparación y, si
  sigue mal, no se aplica nada y se le dice a la persona.
- **Transacción y concurrencia:** el turno aplica todo o nada; si el proyecto cambió
  mientras el modelo pensaba (otra pestaña), 409 sin pisar nada (`expected` en
  `add_version`).
- **Modo básico:** sin clave o con `FAKE_AI=1` responde `ai/agent_basic.py` (ocultar/mostrar
  secciones, esquema, estilo, título, gráfico del canesú). Con él, `make eval-agente` da
  6/15: mide el ejecutor, no al modelo. Dice "No entendí" en vez de inventar.
- **Rol `agent`:** `AI_MODEL_AGENT` opcional (cae a `AI_MODEL`).
- **Límite conocido:** un pedido vago ("hacelo más lindo") el modelo lo interpreta y
  cambia el estilo; queda visible en la lista de acciones y se deshace con un clic.
  Si molesta, endurecer la regla 4 del prompt.

### Ajustes de H5
- Iframe con `src` directo (no `srcdoc`): el API manda `frame-ancestors` con `CORS_ORIGINS` y el middleware
  deja de poner `X-Frame-Options: DENY` solo en esa respuesta. Sin esto la vista salía bloqueada.
- Textos de la pantalla solo en español (la web vieja tiene i18n de 2000 líneas; no se reutiliza).
- Sin adjuntar fotos en medio del chat y sin chips de sugerencias: quedan para H6 / uso real.
- `uvicorn` necesita `--env-file .env` para usar la IA real (sin eso responde el intérprete básico).
- No probado: vista en móvil real ni lector de pantalla; descarga clic en el navegador (solo `curl`: ZIP 200).

### Ajustes posteriores a H6: portada con fotos (2026-12-01, D050)
- Feedback de Leo tras enviar un PDF a Marcela: la portada mostraba el esquema en vez de las fotos
  y el agente no podía trabajar con ellas. Ahora las fotos son del proyecto (tabla `fotos`, sin EXIF)
  y `Receta.portada` (fotos, fondo desenfocado, fuente del título, decoraciones) se edita con
  `cambiar_portada`. Eval del agente: 23/23 con deepseek-v4.1-flash-fast (4 casos nuevos).
- Límites: el fondo cubre el área de contenido (respeta márgenes), no la hoja entera; el agente no
  ve las fotos (las nombra la persona: "la primera"); fuentes manuscrita/redondeada dependen del
  sistema. Probado: PDF/imagen de la portada en esta máquina; no probado: la subida desde la web.

### Ajustes de H4

- **Los tonos son reescritura por IA, no sustitución:** `desarrollado` (sin abreviaturas)
  y `principiante` (más aclaraciones breves) los escribe el modelo pasaje por pasaje y el
  código verifica que las cifras sean idénticas y en el mismo orden. Un pasaje que no pasa
  queda con su texto original (el mensaje dice cuántos).
- **Vocabulario del glosario:** los dígitos de abreviaturas como `m1l` o `2pjd` (y de su
  significado "2 puntos juntos…") no cuentan como cifras; todo lo demás sí.
- **Sin prosa vieja:** cada reescritura se guarda con el hash del texto original; si cambian
  talle, hilo o idioma, el original cambia y vuelve el texto determinista. Se re-verifica al
  mostrar.
- **Por idioma:** `reescribir_texto` acepta `idioma` para dejar reescrito el texto de otro
  idioma sin cambiar el del documento.
- **API:** la vista del proyecto y el historial no devuelven los textos largos, solo
  cuántos pasajes (`pasajes`). Prompt del agente pasó a v2.

## 11c. Registro de decisiones

Las decisiones de fondo viven en `DECISIONS.md`; este índice dice dónde está cada una.

| Id | Decisión | Hito |
|---|---|---|
| D043 | Render único HTML → PDF con WeasyPrint; macOS/Docker requieren pango | H0 |
| D044 | Receta de presentación cerrada en vez de documento por componentes | H1 |
| D045 | Proyectos con versiones y acciones cerradas, transaccionales | H2 |
| D046 | Agente de un solo JSON por turno (no tool calling); guardas de números | H3 |
| D047 | Prosa por IA validada por cifras, con clave por hash del original | H4 |
