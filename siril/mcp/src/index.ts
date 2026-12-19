#!/usr/bin/env node
// sirilastropilot-mcp — Servidor MCP de SirilAstroPilot: ofrece las herramientas de Siril al modelo.
// Copyright (c) 2026 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
//
// Cómo llega a Siril: el puente siril/puente/SirilAstroPilot.py (lanzado desde el menú de scripts de Siril)
// escucha en 127.0.0.1 en el puerto de ~/.sirilastropilot/puente.json. Cada llamada es una línea JSON
// { id, token, herramienta, args } y la respuesta otra línea JSON. El puente solo ejecuta herramientas de su
// lista blanca (herramientas.LISTA), una detrás de otra en un único hilo. Sin eval ni código libre.

import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import {
  CallToolRequestSchema,
  ListToolsRequestSchema,
  ListResourcesRequestSchema,
  ReadResourceRequestSchema,
} from "@modelcontextprotocol/sdk/types.js";
import { randomUUID } from "node:crypto";
import { existsSync, readFileSync, readdirSync, statSync } from "node:fs";
import { createConnection } from "node:net";
import { dirname, join, resolve, relative, sep } from "node:path";
import { homedir } from "node:os";
import { fileURLToPath } from "node:url";
import { Pasos, validar, instrucciones } from "./pasos.js";

const VERSION = "0.1.0";

// --- Rutas --------------------------------------------------------------------------------------------------

const AQUI = dirname(fileURLToPath(import.meta.url));          // siril/mcp/dist
const SIRIL_DIR = resolve(AQUI, "..", "..");                    // siril/
const REPO = resolve(SIRIL_DIR, "..");                          // raíz del repo
const GUIA = process.env.SIRILASTROPILOT_GUIA ?? join(REPO, "guia");
const MANIFIESTO = process.env.SIRILASTROPILOT_MANIFIESTO ?? join(SIRIL_DIR, "herramientas", "manifiesto.json");
const DATOS = process.env.SIRILASTROPILOT_DATOS ?? join(homedir(), ".sirilastropilot");
// Tiempo máximo de espera dentro de una llamada: por debajo del límite de ~60 s de los clientes MCP.
const ESPERA_MAX_S = Number(process.env.SIRILASTROPILOT_ESPERA_S ?? 45);
// Igual que piastropilot: COMPACTO=1 usa el "resumen" de cada herramienta; FASE=lineal | no-lineal filtra por paso.
const COMPACTO = /^(1|true|si|sí|yes)$/i.test(process.env.SIRILASTROPILOT_COMPACTO ?? "");
const FASE = (process.env.SIRILASTROPILOT_FASE ?? "").trim().toLowerCase();
// Lista según el programa (19 dic 2026): Claude Desktop arranca todos los MCP configurados y manda las herramientas de
// todos aunque el programa esté cerrado (15 000–35 000 tokens por MCP). Con Siril cerrado sólo se ofrece «estado»;
// cuando el puente contesta, la lista completa y se avisa al cliente (tools/list_changed). SIRILASTROPILOT_SIEMPRE=1 ofrece
// siempre la lista completa (los chats de Siril y SAS lo ponen).
const SIEMPRE = /^(1|true|si|sí|yes)$/i.test(process.env.SIRILASTROPILOT_SIEMPRE ?? "");
let listaCompleta = SIEMPRE;
// Modo por pasos (19 dic 2026, por defecto): con el puente abierto el cliente ve sólo estado, paso y ejecutar (~1 500
// tokens fijos en vez de 15 000–35 000). SIRILASTROPILOT_COMPLETO=1 (o _SIEMPRE=1) da la lista entera como antes.
const COMPLETO = /^(1|true|si|sí|yes)$/i.test(process.env.SIRILASTROPILOT_COMPLETO ?? "");
const MODO_PASOS = !COMPLETO && !SIEMPRE;
// Instrucciones de conexión: resumen de SKILL.md (no en los chats, que ya llevan la guía entera en su prompt).
const INSTRUCCIONES = !SIEMPRE && !/^(0|false|no)$/i.test(process.env.SIRILASTROPILOT_INSTRUCCIONES ?? "");
const ANEXO = "anexos/I-siril.md";

// --- Manifiesto ---------------------------------------------------------------------------------------------

interface Funcion {
  nombre: string;
  nivel: "lectura" | "copias" | "vista" | "disco" | "libre";
  timeout_s: number;
  descripcion: string;
  resumen?: string;
  paso?: string;
  params: Record<string, unknown>;
}

function leerManifiesto(): Funcion[] {
  const m = JSON.parse(readFileSync(MANIFIESTO, "utf-8"));
  return (m.funciones as Funcion[]).filter((f) => f.nivel !== "libre");
}

function herramientasVisibles(): Funcion[] {
  const todas = leerManifiesto();
  if (FASE !== "lineal" && FASE !== "no-lineal") return todas;
  return todas.filter((f) => !f.paso || f.paso.startsWith(FASE + "/"));
}

// --- Puente -------------------------------------------------------------------------------------------------

interface Respuesta {
  id?: string;
  estado: "ok" | "error";
  herramienta?: string;
  resultado?: unknown;
  error?: string;
  duracion_ms?: number;
}

function conexion(): { puerto: number; token: string } {
  const pj = join(DATOS, "puente.json");
  if (!existsSync(pj))
    throw new Error("El puente de Siril no está abierto. En Siril: Scripts > SirilAstroPilot (deja la ventana del script abierta) y repite.");
  const { puerto } = JSON.parse(readFileSync(pj, "utf-8"));
  const token = readFileSync(join(DATOS, "token"), "utf-8").trim();
  return { puerto: Number(puerto), token };
}

// Una petición = una conexión TCP. El puente responde cuando la herramienta termina (puede tardar minutos).
function pedir(herramienta: string, args: unknown, id: string = randomUUID()): Promise<Respuesta> {
  return new Promise((res) => {
    let c: { puerto: number; token: string };
    try { c = conexion(); } catch (e) { return res({ id, estado: "error", error: (e as Error).message }); }
    const s = createConnection({ host: "127.0.0.1", port: c.puerto });
    let buf = "";
    let hecho = false;
    const fin = (r: Respuesta) => { if (!hecho) { hecho = true; s.destroy(); res(r); } };
    s.setEncoding("utf-8");
    s.on("connect", () => s.write(JSON.stringify({ id, token: c.token, herramienta, args: args ?? {} }) + "\n"));
    s.on("data", (d: string) => {
      buf += d;
      const n = buf.indexOf("\n");
      if (n >= 0) {
        try { fin(JSON.parse(buf.slice(0, n)) as Respuesta); }
        catch { fin({ id, estado: "error", error: "Respuesta del puente no válida." }); }
      }
    });
    s.on("error", (e: NodeJS.ErrnoException) => fin({ id, estado: "error", error: e.code === "ECONNREFUSED"
      ? `No hay puente escuchando en el puerto ${c.puerto}. ¿Se cerró el script en Siril? Vuelve a lanzarlo.`
      : `Error de conexión con el puente: ${e.message}` }));
    s.on("close", () => fin({ id, estado: "error", error: "El puente cerró la conexión sin responder." }));
  });
}

// Trabajos que pasan de ESPERA_MAX_S: la promesa sigue viva y se recoge con estado(trabajo).
const trabajos = new Map<string, { herramienta: string; lanzado: number; promesa: Promise<Respuesta>; r?: Respuesta }>();

const esperarHasta = <T>(p: Promise<T>, s: number) =>
  Promise.race([p, new Promise<null>((r) => setTimeout(() => r(null), s * 1000))]);

// --- Respuestas ---------------------------------------------------------------------------------------------

type Bloque = { type: "text"; text: string } | { type: "image"; data: string; mimeType: string };

const texto = (t: string, error = false) => ({ content: [{ type: "text" as const, text: t }] as Bloque[], ...(error ? { isError: true } : {}) });

// --- Previas como imágenes (19 dic 2026) ----------------------------------------------------------------------
// Antes el resultado sólo llevaba el JSON con las rutas de los JPG: Claude (Desktop/Code) no veía ni enseñaba las
// previas de los pasos ni las de los candidatos. Ahora se adjuntan como contenido de imagen: en una comparación, la de
// partida y los MAX_IMAGENES mejores candidatos (recomendado, luego sin no_cumple, luego por fallos), cada uno con su
// etiqueta y hasta dos imágenes (resultado + lo que quita, o resultado + recorte al 100 %); en un paso, sus JPG.
// SIRILASTROPILOT_IMAGENES=0 lo desactiva.
const MAX_IMAGENES = Math.max(0, Number(process.env.SIRILASTROPILOT_IMAGENES ?? 6));
// Plancha (19 dic 2026): en una comparación, UNA imagen con la de partida y los 6 mejores (la hace el puente,
// herramientas/plancha.py) en vez de una por previa: en M31, 13 680 → 2 773 tokens de previas. Las sueltas siguen en
// disco y en el JSON; verPrevia las enseña en detalle. SIRILASTROPILOT_PLANCHA=0 vuelve a las sueltas (limitadas por IMAGENES).
const PLANCHA = (process.env.SIRILASTROPILOT_PLANCHA ?? "1").trim() !== "0";
const MAX_BYTES_IMAGEN = 3_000_000;                  // un JPG final a tamaño completo no se adjunta (se da la ruta)

type Obj = Record<string, unknown>;
const esObj = (x: unknown): x is Obj => !!x && typeof x === "object" && !Array.isArray(x);
const esJpg = (x: unknown): x is string => typeof x === "string" && /\.jpe?g$/i.test(x);

function imagen(ruta: string): Bloque | null {
  try {
    const st = statSync(ruta);
    if (!st.isFile() || st.size > MAX_BYTES_IMAGEN) return null;
    return { type: "image", data: readFileSync(ruta).toString("base64"), mimeType: "image/jpeg" };
  } catch { return null; }
}

function ordenCandidatos(cs: Obj[], recomendado: unknown): Obj[] {
  const clave = (c: Obj, i: number): [number, number, number] => {
    const rec = c.recomendado === true || (recomendado != null && c.id === recomendado);
    const nc = c.no_cumple;
    return [rec ? 0 : 1, Array.isArray(nc) ? nc.length : nc ? 1 : 0, i];
  };
  return cs.map((c, i) => ({ c, k: clave(c, i) }))
    .sort((a, b) => a.k[0] - b.k[0] || a.k[1] - b.k[1] || a.k[2] - b.k[2]).map((x) => x.c);
}

function jpgsDePaso(o: unknown, prof = 0, out: string[] = []): string[] {
  if (prof > 3) return out;
  if (Array.isArray(o)) for (const v of o) jpgsDePaso(v, prof + 1, out);
  else if (esObj(o)) for (const [k, v] of Object.entries(o)) {
    if (esJpg(v)) { if ((k === "fichero" || k.startsWith("previa") || k.endsWith("jpg")) && !out.includes(v)) out.push(v); }
    else if (v && typeof v === "object") jpgsDePaso(v, prof + 1, out);
  }
  return out;
}

function previas(res: unknown): Bloque[] {
  if (MAX_IMAGENES <= 0 || !esObj(res)) return [];
  const out: Bloque[] = [];
  const poner = (etiqueta: string, rutas: unknown[]) => {
    const imgs = rutas.filter(esJpg).map(imagen).filter((b): b is Bloque => b !== null);
    if (imgs.length) out.push({ type: "text", text: etiqueta }, ...imgs);
  };
  const cs = Array.isArray(res.candidatos) ? (res.candidatos as unknown[]).filter(esObj).filter((c) => c.id) : [];
  if (cs.some((c) => esJpg(c.previa))) {
    const orden = ordenCandidatos(cs, res.recomendado);
    const pl = PLANCHA && esJpg(res.plancha) ? imagen(res.plancha) : null;
    if (pl) {
      const ids = Array.isArray(res.plancha_orden) ? (res.plancha_orden as unknown[]).map(String) : orden.slice(0, 6).map((c) => String(c.id));
      const lineas = ids.map((id, i) => {
        const c = cs.find((x) => x.id === id) ?? {};
        const rec = c.recomendado === true || id === res.recomendado;
        const nc = Array.isArray(c.no_cumple) && c.no_cumple.length ? ` · ✗ ${c.no_cumple.length} no_cumple` : "";
        return `${i + 1}. ${id} — ${String(c.metodo ?? "")}${rec ? " ★ recomendado" : ""}${nc}`;
      });
      const resto = orden.length - ids.length;
      return [{ type: "text", text: "PLANCHA DE PREVIAS (enséñasela al usuario con el número, método y métricas de cada uno; "
        + "arriba a la izquierda la de partida, luego los mejores en orden; en cada candidato, el resultado y lo que quita "
        + "(en gradiente, el gradiente eliminado) o el recorte al 100 %)"
        + `${resto > 0 ? `; +${resto} candidatos más en el JSON` : ""}. Para ver uno en detalle: verPrevia(ficheros=[rutas `
        + "previa, previa_quita o previa_recorte del JSON]).\n" + lineas.join("\n") }, pl];
    }
    const top = orden.slice(0, MAX_IMAGENES);
    if (esObj(res.original)) poner("De partida (original)", [res.original.previa, res.original.previa_recorte]);
    top.forEach((c, i) => {
      const rec = c.recomendado === true || c.id === res.recomendado;
      const nc = Array.isArray(c.no_cumple) && c.no_cumple.length ? ` · ✗ ${c.no_cumple.length} no_cumple` : "";
      poner(`${i + 1}. ${c.id} — ${String(c.metodo ?? "")}${rec ? " ★ recomendado" : ""}${nc}`,
        [c.previa, esJpg(c.previa_quita) ? c.previa_quita : c.previa_recorte]);
    });
    if (!out.length) return [];
    const resto = orden.length - top.length;
    out.unshift({ type: "text", text: `PREVIAS (enséñaselas al usuario con su número, método y métricas; mejores primero`
      + `${resto > 0 ? `; sólo las ${top.length} mejores, +${resto} más en el JSON` : ""}). En cada candidato: resultado y `
      + "lo que quita (en gradiente, el gradiente eliminado) o el recorte al 100 % del centro." });
    return out;
  }
  const rutas = jpgsDePaso(res).slice(0, MAX_IMAGENES);
  rutas.forEach((r) => poner(`Previa: ${r}`, [r]));
  return out;
}

function formatear(r: Respuesta) {
  if (r.estado === "error") return texto(`Error en ${r.herramienta ?? "la petición"}: ${r.error}`, true);
  const t = texto(`${r.herramienta} (${((r.duracion_ms ?? 0) / 1000).toFixed(1)} s):\n${JSON.stringify(r.resultado, null, 1)}`);
  t.content.push(...previas(r.resultado));
  return t;
}

type Recogido = { encontrado?: boolean; respuesta?: Respuesta; en_marcha?: boolean; en_cola?: boolean; herramienta?: string; desde_s?: number };

async function estado(args: { trabajo?: string; esperar_s?: number }) {
  const lineas: string[] = [];
  if (args?.trabajo) {
    const t = trabajos.get(args.trabajo);
    if (!t) {
      // Otro proceso del MCP (cliente reiniciado) o ya recogido: el puente guarda las últimas respuestas (19 dic 2026).
      // Espera como con un trabajo propio: pregunta cada 2 s hasta esperar_s.
      const seg = Math.max(0, Math.min(ESPERA_MAX_S, args.esperar_s ?? ESPERA_MAX_S));
      const hasta = Date.now() + seg * 1000;
      let x: Recogido | null = null;
      let fallo = "";
      for (;;) {
        const g = await pedir("__recoger", { id: args.trabajo });
        x = g.estado === "ok" ? (g.resultado as Recogido) : null;
        fallo = g.estado === "ok" ? "" : String(g.error ?? "sin respuesta");
        if (x?.encontrado && x.respuesta) return formatear(x.respuesta);
        if (!(x?.en_marcha || x?.en_cola) || Date.now() >= hasta) break;
        await new Promise((ok) => setTimeout(ok, 2000));
      }
      if (x?.en_marcha) lineas.push(`Trabajo ${args.trabajo} (${x.herramienta}) sin terminar: sigue en marcha en Siril desde hace ${x.desde_s} s; vuelve a llamar a estado con este trabajo.`);
      else if (x?.en_cola) lineas.push(`Trabajo ${args.trabajo} sin terminar: en cola en Siril; vuelve a llamar a estado con este trabajo.`);
      else if (fallo) lineas.push(`Trabajo ${args.trabajo}: no he podido preguntar al puente (${fallo}).`);
      else lineas.push(`Trabajo ${args.trabajo}: desconocido (ni en marcha ni entre las últimas respuestas guardadas).`);
    }
    else {
      const seg = Math.max(0, Math.min(ESPERA_MAX_S, args.esperar_s ?? ESPERA_MAX_S));
      const r = t.r ?? (await esperarHasta(t.promesa, seg));
      if (r) { trabajos.delete(args.trabajo); return formatear(r); }
      lineas.push(`Trabajo ${args.trabajo} (${t.herramienta}) sin terminar tras ${Math.round((Date.now() - t.lanzado) / 1000)} s.`);
    }
  }
  const e = await pedir("__estado", {});
  if (e.estado === "ok") {
    if (!listaCompleta) {
      listaCompleta = true;
      avisarLista();
      lineas.push(MODO_PASOS ? `Herramientas de Siril cargadas por pasos: paso(<código>) da la ficha y las herramientas de cada paso, ejecutar(funcion, args) las lanza. Si tu cliente no ve paso ni ejecutar, empieza una conversación nueva con Siril abierto.${reglasPendientes ? " ANTES DE PROCESAR, paso('reglas'): las reglas de la guía no llegaron al conectar (Siril estaba cerrado)." : ""}`
        : `Herramientas de Siril cargadas (${herramientasVisibles().length}). Si tu cliente no las ve todavía, empieza una conversación nueva con Siril abierto.`);
    }
    const x = e.resultado as { version: string; ejecutando: { herramienta: string; desde_s: number } | null; en_cola: number };
    lineas.push(`Puente de Siril: abierto (versión ${x.version})`);
    lineas.push(x.ejecutando ? `Ejecutando: ${x.ejecutando.herramienta} desde hace ${x.ejecutando.desde_s} s` : "Ejecutando: nada");
    lineas.push(`En cola: ${x.en_cola}`);
  } else lineas.push(`Puente de Siril: NO disponible (${e.error})`);
  if (trabajos.size) lineas.push(`Trabajos de esta sesión sin recoger: ${[...trabajos.keys()].join(", ")}`);
  return texto(lineas.join("\n"));
}

async function llamar(f: Funcion, args: unknown) {
  const id = randomUUID();
  const promesa = pedir(f.nombre, args, id);
  const r = await esperarHasta(promesa, Math.min(f.timeout_s, ESPERA_MAX_S));
  if (r) return formatear(r);
  const t = { herramienta: f.nombre, lanzado: Date.now(), promesa } as { herramienta: string; lanzado: number; promesa: Promise<Respuesta>; r?: Respuesta };
  promesa.then((x) => { t.r = x; });
  trabajos.set(id, t);
  return texto(`${f.nombre} sigue en marcha (trabajo ${id}). Llama a estado con trabajo="${id}": espera hasta ${ESPERA_MAX_S} s por llamada y devuelve el resultado en cuanto termine. No lances otra herramienta pesada mientras tanto (Siril las hace en cola, una detrás de otra).`);
}

// --- Recursos: la guía (compartida con PixInsight) ----------------------------------------------------------

function fichasGuia(): string[] {
  const r: string[] = [];
  const recorrer = (d: string) => {
    for (const n of readdirSync(d)) {
      const p = join(d, n);
      if (statSync(p).isDirectory()) recorrer(p);
      else if (n.endsWith(".md") && n !== "perfil.md") r.push(relative(GUIA, p).split(sep).join("/"));
    }
  };
  try { recorrer(GUIA); } catch { /* sin guía */ }
  return r.sort();
}

// --- Servidor -----------------------------------------------------------------------------------------------

let avisarLista: () => void = () => {};
let reglasPendientes = false;      // conectó con Siril cerrado: las reglas no fueron en las instrucciones
const instruccionesCerrado = `Guía de procesado de astrofotografía (skill astro-procesado) para Siril. Siril está cerrado ahora. `
  + `Cuando el usuario quiera procesar en Siril: que lo abra, llama a estado y luego a paso('reglas') (las reglas de la guía, `
  + `obligatorias antes de procesar); después paso(<código>) por cada paso y ejecutar(funcion, args).`;

// ¿Contesta el puente? Sin puente, pedir() falla al momento (sin puente.json o conexión rechazada); si tarda más de
// 1,5 s es que hay alguien escuchando (el puente ocupado con una herramienta): cuenta como abierto.
async function puenteAbierto(): Promise<boolean> {
  const r = await esperarHasta(pedir("__estado", {}), 1.5);
  return r === null || r.estado === "ok";
}

async function main() {
  // Con los dos MCP configurados (SAS y Siril), el cliente recibía el resumen de reglas dos veces (~1 970 tokens cada
  // uno). Ahora sólo lo manda el del programa abierto al conectar; el otro, una línea, y las reglas con paso('reglas').
  const reglasCortas = INSTRUCCIONES && MODO_PASOS && !(await puenteAbierto());
  if (reglasCortas) reglasPendientes = true;
  const server = new Server({ name: "sirilastropilot", version: VERSION }, { capabilities: { tools: { listChanged: true }, resources: {} },
      ...(INSTRUCCIONES ? { instructions: reglasCortas ? instruccionesCerrado : instrucciones(GUIA, "Siril") } : {}) });
  avisarLista = () => { server.sendToolListChanged().catch(() => { /* cliente sin avisos */ }); };

  const herramientaEstado = {
    name: "estado",
    description: `Estado del puente de Siril: si está abierto, qué herramienta se ejecuta y cuántas hay en cola. Con trabajo=<id> espera (hasta ${ESPERA_MAX_S} s por llamada) y recoge el resultado de una herramienta larga; si aún no ha terminado, vuelve a llamar.`,
    inputSchema: { type: "object", properties: {
      trabajo: { type: "string", description: "Id de trabajo devuelto por una herramienta larga." },
      esperar_s: { type: "number", description: `Segundos máximos de espera (0–${ESPERA_MAX_S}). 0 = solo mirar.` },
    } },
  };
  const herramientaCerrado = { ...herramientaEstado, description: `Siril no está abierto (o su puente no contesta), así que sus `
    + `herramientas de procesado no están cargadas. Abre Siril y su script del puente y llama a estado: `
    + `carga la lista completa. ` + herramientaEstado.description };
  const herramientaPaso = {
    name: "paso",
    description: "Guía y herramientas de Siril por pasos: devuelve la ficha del paso (guia/), su fila de la tabla «Herramientas "
      + "por paso» del anexo y las herramientas que tocan con sus parámetros. Llámalo al empezar cada paso; no hace falta leer "
      + "la ficha aparte. También paso('siempre') (las de siempre), paso('lineal'|'no_lineal'|'todas') (lista con resumen) o "
      + "paso('<herramienta>') (su esquema).",
    inputSchema: { type: "object", required: ["paso"], properties: { paso: { type: "string", description:
      "Código de la tabla del anexo (L1…L17, NL1…NL11), 'cometa', 'siempre', 'lineal', 'no_lineal', 'todas', 'reglas' (reglas de la guía) o el nombre de una herramienta." } } },
  };
  const herramientaEjecutar = {
    name: "ejecutar",
    description: "Ejecuta una herramienta de Siril de la lista blanca (las que da paso()) con sus argumentos, validados contra "
      + "su esquema. Devuelve lo mismo que la herramienta, con las previas como imágenes; si tarda, un trabajo para estado.",
    inputSchema: { type: "object", required: ["funcion"], properties: {
      funcion: { type: "string", description: "Nombre exacto de la herramienta (p. ej. gradienteCandidatos)." },
      args: { type: "object", description: "Sus argumentos, según el esquema que devuelve paso()." },
    } },
  };

  server.setRequestHandler(ListToolsRequestSchema, async () => {
    if (!listaCompleta && await puenteAbierto()) listaCompleta = true;
    if (!listaCompleta) return { tools: [herramientaCerrado] };
    if (MODO_PASOS) return { tools: [herramientaEstado, herramientaPaso, herramientaEjecutar] };
    return {
      tools: [herramientaEstado, ...herramientasVisibles().map((f) => ({
        name: f.nombre,
        description: `${COMPACTO && f.resumen ? f.resumen : f.descripcion}${f.paso ? ` (ficha: guia/${f.paso})` : ""} [nivel: ${f.nivel}]`,
        inputSchema: f.params,
      }))],
    };
  });

  server.setRequestHandler(CallToolRequestSchema, async (req) => {
    const { name, arguments: args } = req.params;
    try {
      if (name === "estado") return await estado((args ?? {}) as { trabajo?: string; esperar_s?: number });
      if (name === "paso") {
        if (/^(reglas|rules|guia|guía)$/i.test(String((args as { paso?: unknown })?.paso ?? "").trim())) {
          reglasPendientes = false;
          return texto(instrucciones(GUIA, "Siril") || "No encuentro guia/SKILL.md.");
        }
        const funcs = leerManifiesto();
        return texto(JSON.stringify(new Pasos(GUIA, ANEXO, funcs).leer(String((args as { paso?: unknown })?.paso ?? ""), funcs), null, 1));
      }
      if (name === "ejecutar") {
        const a = (args ?? {}) as { funcion?: unknown; args?: unknown };
        const f = leerManifiesto().find((x) => x.nombre === a.funcion);
        if (!f) return texto(`Herramienta desconocida: ${String(a.funcion)}. Mira las de cada paso con paso(<código>).`, true);
        const fargs = a.args ?? {};
        const err = validar(fargs, f.params as Parameters<typeof validar>[1]);
        if (err.length) return texto(`Argumentos no válidos para ${f.nombre}:\n- ${err.join("\n- ")}\nEsquema: ${JSON.stringify(f.params)}`, true);
        return await llamar(f, fargs);
      }
      const f = leerManifiesto().find((x) => x.nombre === name);
      if (!f) return texto(`Herramienta desconocida: ${name}`, true);
      return await llamar(f, args ?? {});
    } catch (e) {
      return texto(String((e as Error)?.message ?? e), true);
    }
  });

  server.setRequestHandler(ListResourcesRequestSchema, async () => ({
    resources: fichasGuia().map((r) => ({ uri: `guia:///${r}`, name: r, mimeType: "text/markdown" })),
  }));

  server.setRequestHandler(ReadResourceRequestSchema, async (req) => {
    const rel = req.params.uri.replace(/^guia:\/\/\//, "");
    const ruta = resolve(GUIA, rel);
    if (!ruta.startsWith(resolve(GUIA)) || !fichasGuia().includes(rel)) throw new Error(`Recurso no válido: ${req.params.uri}`);
    return { contents: [{ uri: req.params.uri, mimeType: "text/markdown", text: readFileSync(ruta, "utf-8") }] };
  });

  await server.connect(new StdioServerTransport());
  console.error(`sirilastropilot-mcp ${VERSION} listo. Guía: ${GUIA}. Manifiesto: ${MANIFIESTO}. Datos: ${DATOS}`);
}

main().catch((e) => {
  console.error("sirilastropilot-mcp no ha podido arrancar:", e);
  process.exit(1);
});
