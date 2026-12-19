# Tokens fijos por interfaz (19 dic 2026)

Lo que viaja en **cada mensaje** antes de la conversación: instrucciones y lista de herramientas. Medido en caracteres; tokens ≈ caracteres / 3,5 (el mismo criterio que `pruebas/guia/indice_tokens.py`). Las cifras cambian con la guía y los manifiestos: para rehacerlas, mira cómo se midió abajo.

## Qué guía lee cada uno

| Quién | De dónde sale la guía |
|---|---|
| IA local (Qwen/Strata) en los chats | `guia/` del repo: `prompt_sistema()` del `chat.py` mete `SKILL.md` (sin frontmatter) y el anexo (K en SAS, I en Siril) |
| Claude (CLI) en los chats de Siril y SAS | `guia/` del repo: el mismo `prompt_sistema.md`, pasado con `--append-system-prompt-file` en cada turno |
| Claude Code | `guia/` del repo, por el enlace `~/.claude/skills/astro-procesado-pixinsight-repo` |
| Claude Desktop / claude.ai | la copia subida a mano: hay que resubirla cada vez que cambia `SKILL.md` |

## Medidas

| Pieza | Caracteres | Tokens ≈ |
|---|---:|---:|
| `guia/SKILL.md` | 22 674 | 6 500 |
| `guia/anexos/K-saspro.md` | 32 903 | 9 400 |
| `guia/anexos/I-siril.md` | 30 284 | 8 700 |
| `prompt_sistema.md` del chat de SAS (SKILL + anexo K + texto del chat) | 63 124 | 18 000 |
| `prompt_sistema.md` del chat de Siril (SKILL + anexo I + texto del chat) | 60 665 | 17 300 |
| Herramientas de SAS (85), descripción larga | 123 182 | 35 200 |
| Herramientas de SAS, compactas (`resumen`) | 82 011 | 23 400 |
| Herramientas de Siril (63), descripción larga | 88 061 | 25 200 |
| Herramientas de Siril, compactas | 52 684 | 15 100 |

## Total fijo por mensaje

| Interfaz | Composición | Tokens ≈ |
|---|---|---:|
| Chat de SAS, Claude (CLI) | prompt 18 000 + herramientas compactas 23 400 (+ prompt propio de Claude Code) | 41 000 |
| Chat de Siril, Claude (CLI) | prompt 17 300 + herramientas compactas 15 100 (+ prompt propio de Claude Code) | 32 000 |
| Claude Desktop antes del 19 dic (sin `COMPACTO`) | SAS 35 200 + Siril 25 200 + PixInsight y photocraft si están activos + `SKILL.md` 6 500 + fichas y anexo que abra | 45 000–70 000+ |
| Claude Desktop desde el 19 dic (`COMPACTO=1` en SAS y Siril) | SAS 23 400 + Siril 15 100 + `SKILL.md` 6 500 + fichas y anexo | ~45 000; ~30 000 con un solo MCP activo |

Igual en todas: las previas (con `previas()` del MCP, hasta 13 imágenes por comparación: original + 6 candidatos × 2) y los resultados de las herramientas. Ninguna interfaz quita las imágenes viejas del contexto.

La parte fija va en caché en las dos aplicaciones: cuenta sobre todo para el límite de contexto y la primera llamada; el coste de cada mensaje siguiente es mucho menor.

## Cambio aplicado en Claude Desktop (19 dic 2026)

En `%APPDATA%\Claude\claude_desktop_config.json`:

- `setiastropilot` → `"env": {"SETIASTROPILOT_COMPACTO": "1"}`
- `sirilastropilot` → `"env": {"SIRILASTROPILOT_COMPACTO": "1"}`

Copia de antes: `claude_desktop_config.json.antes-compacto-2026-12-19` en la misma carpeta. Se aplica al reiniciar Desktop del todo (también desde la bandeja). Ahorro: ~12 000 tokens en SAS y ~10 000 en Siril. Lo siguiente que más ahorra es desactivar en Desktop los MCP que no se usan en esa conversación (PixInsight ya no está en el proyecto). El instalador (`instalar/instalar.ps1`) registra los MCP con `COMPACTO=1` desde el 19 dic 2026 (conserva las demás variables de `env`).

## MCP según el programa abierto (19 dic 2026)

Con el programa cerrado, cada MCP sólo ofrece `estado`: unos 790 caracteres (~200 tokens) en vez de 139 700 (SAS, 86 herramientas con la descripción larga) o 100 200 (Siril, 64). Cuando el puente contesta, da la lista completa y avisa al cliente con `tools/list_changed`. Con Desktop y los dos MCP, trabajando sólo en SAS: el MCP de Siril pasa de ~15 000 tokens compactos a ~200. Si Claude Desktop no recarga la lista con el aviso, hay que abrir el programa antes de empezar la conversación. `*_SIEMPRE=1` vuelve a la lista completa siempre (los chats lo ponen).

## Cómo se midió

- Prompts: `wc -c ~/.setiastropilot/chat/prompt_sistema.md ~/.sirilastropilot/chat/prompt_sistema.md` (los escribe el chat en cada turno).
- Herramientas: suma, por cada función del manifiesto (`sas/herramientas/manifiesto.json`, `siril/herramientas/manifiesto.json`) que no sea de nivel `libre`, de la longitud de la descripción (o de `resumen` en compacto) más la de `params` en JSON. No incluye el envoltorio JSON del protocolo MCP, así que el valor real es algo mayor.

## MCP por pasos (19 dic 2026, por defecto)

Con el programa abierto, el cliente ve sólo `estado`, `paso` y `ejecutar`. Medido con el puente falso (JSON de `tools/list` entero, con `COMPACTO=1`):

| Lista | SAS | Siril |
|---|---:|---:|
| Por pasos (`estado` + `paso` + `ejecutar`) | 1 745 car. (~500 tokens) | 1 742 car. (~500 tokens) |
| Completa compacta (`*_COMPLETO=1`) | 91 834 car. (~26 200) | 60 199 car. (~17 200) |
| Completa larga (sin `COMPACTO`) | 139 741 car. (~40 000) | 100 237 car. (~28 600) |

Lo que trae cada `paso()` (sólo cuando se pide, y sustituye a leer la ficha): L9 18 900 car. (~5 400 tokens) en SAS y 18 400 en Siril; NL1 18 600 / 17 300; `paso('siempre')` 14 500 / 9 200; `paso('lineal')` (lista con resumen) 5 800 / 4 800; `paso('<herramienta>')` 3 800–4 900.

Claude Desktop con SAS y Siril configurados, trabajando en SAS: ~500 (SAS por pasos) + ~200 (Siril cerrado) + `SKILL.md` ~6 500 ≈ **7 200 tokens fijos**, más lo que traiga cada `paso()`. Antes de hoy: 45 000–70 000+.

Nota: las medidas de arriba («Herramientas … compactas: 82 011») sólo suman descripciones y parámetros; el JSON real de `tools/list` es algo mayor (91 834 en SAS).

## Instrucciones de conexión (19 dic 2026)

El MCP manda al conectarse un resumen de `SKILL.md` (Principio, Reglas, Imágenes e ids, Siguiente paso, Entorno): 6 878 car., **~1 970 tokens**, igual en SAS y Siril (si están los dos configurados, el cliente recibe las dos copias: ~3 900).

Claude Desktop con SAS abierto, por pasos, **sin subir la skill**: ~500 (herramientas SAS) + ~200 (Siril cerrado) + ~1 970 × 2 (instrucciones) ≈ **4 650 tokens fijos**; con sólo el MCP de SAS configurado, ~2 700. Con la skill subida además (no hace falta): +6 500.

Desde el 19 dic 2026 (tarde), el resumen entero sólo lo manda el MCP cuyo programa contesta al conectar; el otro manda una línea (~90 tokens) y las reglas se piden con `paso('reglas')` (`estado` lo recuerda). Con los dos MCP configurados y SAS abierto: ~500 + ~1 970 (SAS) + ~290 (Siril cerrado: `estado` y una línea) ≈ **2 760 tokens fijos**.

## Comparativa con el SASpro real (19 dic 2026)

Mismo recorrido (M31 HDR: abrir, `gradienteCandidatos`, `estirarCandidatos`, cerrar) en los tres modos: contexto al final ≈ 73 200 tokens con la lista larga (más la skill), ≈ 61 450 con la compacta y ≈ 35 650 por pasos; fijo por petición 44 440 / 32 680 / 600. Resultados idénticos (candidatos, métricas, recomendado, orden de previas) y sin errores. Detalle en [comparativa-tokens-2026-12-19.md](comparativa-tokens-2026-12-19.md).

## Previas en plancha (19 dic 2026)

Rafael eligió la opción C de las tres probadas (A: una imagen de 881 px por previa, 13 680 tokens en gradiente + estirado de M31; B: a 512 px, 4 620; C: una plancha por comparación, 2 773). Desde ahora el MCP y los chats mandan la plancha (`plancha.py`, ~1 530 tokens en gradiente y ~1 240 en estirado); las sueltas siguen en disco y en el JSON, y `verPrevia` enseña una en detalle cuando hace falta (~684 tokens cada una). `*_PLANCHA=0` vuelve a las sueltas. Con esto, el recorrido de M31 por pasos baja de ≈ 35 650 a ≈ 24 970 tokens de contexto al final, −66 % frente a la forma antigua (medido en el SASpro real, con el resumen de reglas de 1 965 que llega al conectar: gradiente 1 553 + estirado 1 240 tokens de imagen; resultados iguales, 15 y 11 candidatos, mismo recomendado; `verPrevia` de un gradiente eliminado, 684).
