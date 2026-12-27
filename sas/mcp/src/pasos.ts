// Modo por pasos del MCP (19 dic 2026): en vez de las 60–85 herramientas, el cliente ve sólo estado, paso y ejecutar.
// paso(<código>) devuelve la ficha del paso, su fila de la tabla «Herramientas por paso» del anexo y las herramientas
// que tocan con sus esquemas; ejecutar(funcion, args) lanza cualquiera de la lista blanca validando los argumentos.
// Es el mismo reparto que sas/herramientas/por_paso.py (carga por paso de los chats), pasado a TypeScript.
// El mismo fichero está en sas/mcp/src y siril/mcp/src: si se cambia uno, copiar al otro.
import { readFileSync, readdirSync, existsSync } from "node:fs";
import { join } from "node:path";

export interface FuncionPaso {
  nombre: string;
  nivel: string;
  descripcion: string;
  resumen?: string;
  paso?: string;
  oculta?: boolean;
  params: Record<string, unknown>;
}

const MAX_FICHA = 12000;
const GRUPOS: Record<string, { herr: string[]; fichas: string[]; ancla?: string; fila: string }> = {
  cometa: { herr: ["apilarCometa", "combinarCometaEstrellas", "transferirColorCometa", "larsonSekanina"],
    fichas: ["anexos/D-flujos-por-tipo-objeto.md#cometas"], ancla: "cometas",
    fila: "Cometas: apilado por el núcleo y por las estrellas, combinación, color y realce de la cola (Larson-Sekanina)." },
};
const ALIAS: Record<string, string> = {
  apilado: "L4", apilar: "L4", subs: "L4", inventario: "L2", mascaras: "NL4", mascara: "NL4", cometas: "cometa",
  comet: "cometa", todo: "todas", all: "todas", faselineal: "lineal", l: "lineal", linear: "lineal",
  nolineal: "no_lineal", "no-lineal": "no_lineal", fasenolineal: "no_lineal", nl: "no_lineal", nonlinear: "no_lineal",
  "non-linear": "no_lineal", always: "siempre",
};
const FASES = ["lineal", "no_lineal"];
const EXTRA: Record<string, string[]> = { L4: ["correccionCosmetica", "alinearPorEstrellas", "inventarioSubs"], L3: ["revisarCalibracion"] };

const sinAcentos = (t: string) => t.normalize("NFD").replace(/\p{Mn}/gu, "").toLowerCase().trim();

function codigos(texto: string): string[] {
  const out: string[] = [];
  for (const m of texto.matchAll(/\b(N?L)(\d+)(?:\s*[–-]\s*(N?L)?(\d+))?/g)) {
    const [pre, a, pre2, b] = [m[1], Number(m[2]), m[3], m[4]];
    if (b && (pre2 ?? pre) === pre) for (let n = a; n <= Number(b); n++) out.push(`${pre}${n}`);
    else { out.push(`${pre}${a}`); if (b) out.push(`${pre2}${Number(b)}`); }
  }
  return out;
}

function codigoDeFicha(rel?: string): string | null {
  const m = /^(lineal|no-lineal)\/(\d+)-/.exec(rel ?? "");
  return m ? (m[1] === "no-lineal" ? "NL" : "L") + Number(m[2]) : null;
}

export function leerFicha(guia: string, rel: string): string {
  const [fichero, ancla] = rel.split("#");
  const t = readFileSync(join(guia, fichero), "utf-8").replace(/\r\n/g, "\n");
  if (!ancla) return t;
  const marca = `<a id="${ancla}"></a>`;
  const i = t.indexOf(marca);
  if (i < 0) return t;
  let j = i + marca.length;
  const h = /^\s*#{2,6} [^\n]*\n/.exec(t.slice(j));   // el título que va justo debajo del ancla es del bloque
  if (h) j += h[0].length;
  const m = /^(?:<a id="|## |---\s*$)/m.exec(t.slice(j));
  return t.slice(i, m ? j + m.index : t.length).trimEnd() + "\n";
}

export class Pasos {
  private tabla = new Map<string, { filas: string[]; herr: Set<string> }>();
  readonly siempre = new Set<string>();
  private nombres: Set<string>;
  private ocultas: Set<string>;

  constructor(private guia: string, private anexo: string, funcs: FuncionPaso[]) {
    this.nombres = new Set(funcs.map((f) => f.nombre));
    this.ocultas = new Set(funcs.filter((f) => f.oculta).map((f) => f.nombre));
    const texto = existsSync(join(guia, anexo)) ? readFileSync(join(guia, anexo), "utf-8").replace(/\r\n/g, "\n") : "";
    const entrada = (c: string) => {
      if (!this.tabla.has(c)) this.tabla.set(c, { filas: [], herr: new Set() });
      return this.tabla.get(c)!;
    };
    for (const m of texto.matchAll(/^\| ((?:N?L)\d[^|]*?) \| (.*) \|\s*$/gm)) {
      const herr = [...m[2].matchAll(/`(\w+)/g)].map((x) => x[1]).filter((n) => this.nombres.has(n));
      for (const c of codigos(m[1])) {
        const e = entrada(c);
        e.filas.push(`| ${m[1]} | ${m[2]} |`);
        herr.forEach((h) => e.herr.add(h));
      }
    }
    for (const [c, ns] of Object.entries(EXTRA)) ns.filter((n) => this.nombres.has(n)).forEach((n) => entrada(c).herr.add(n));
    for (const f of funcs) { const c = codigoDeFicha(f.paso); if (c) entrada(c).herr.add(f.nombre); }
    const m = /\*\*Siempre disponibles:\*\*(.*)/.exec(texto);
    if (m) for (const x of m[1].matchAll(/`(\w+)`/g)) if (this.nombres.has(x[1])) this.siempre.add(x[1]);
    for (const n of ["aplicarCandidato", "abrirImagen", "guardarImagen"]) if (this.nombres.has(n)) this.siempre.add(n);
  }

  normalizar(paso: string): string {
    let p = sinAcentos(String(paso)).replace(/\s+/g, "");
    p = ALIAS[p] ?? p;
    if (["todas", "siempre", ...FASES, ...Object.keys(GRUPOS)].includes(p)) return p;
    const m = /^(nl|l)(\d+)/.exec(p);
    if (!m) throw new Error(`Paso desconocido: ${paso}. Usa un código de la tabla «Herramientas por paso» del anexo `
      + "(L1…L17, NL1…NL11), 'cometa', 'siempre' (las de siempre), la fase entera ('lineal' o 'no_lineal') o 'todas'.");
    return m[1].toUpperCase() + Number(m[2]);
  }

  private faseDe(c: string): string | null {
    return FASES.includes(c) ? c : c.startsWith("NL") ? "no_lineal" : /^L\d/.test(c) ? "lineal" : null;
  }

  /** Lo que devuelve paso(): ficha, fila del anexo y herramientas (con esquema las del paso; con resumen las demás). */
  leer(paso: string, funcs: FuncionPaso[]): Record<string, unknown> {
    const porNombre = new Map(funcs.map((f) => [f.nombre, f]));
    const f0 = porNombre.get(String(paso).trim());
    if (f0) {                                              // paso(<herramienta>): su esquema y el paso donde está
      const enPasos = [...this.tabla].filter(([, e]) => e.herr.has(f0.nombre)).map(([k]) => k);
      return { herramienta: { nombre: f0.nombre, nivel: f0.nivel, descripcion: f0.descripcion, params: f0.params },
        pasos: enPasos, uso: `ejecutar(funcion='${f0.nombre}', args={…})` };
    }
    const c = this.normalizar(paso);
    const conEsquema = (ns: Iterable<string>) => [...ns].filter((n) => porNombre.has(n) && !this.ocultas.has(n)).sort()
      .map((n) => { const f = porNombre.get(n)!; return { nombre: n, nivel: f.nivel, descripcion: f.descripcion, params: f.params }; });
    const conResumen = (ns: Iterable<string>) => [...ns].filter((n) => porNombre.has(n) && !this.ocultas.has(n)).sort()
      .map((n) => { const f = porNombre.get(n)!; return { nombre: n, resumen: f.resumen ?? f.descripcion.slice(0, 200) }; });
    const deSiempre = conResumen(this.siempre);
    if (c === "siempre") return { paso: c, herramientas: conEsquema(this.siempre) };
    if (c === "todas" || FASES.includes(c)) {
      const ns = new Set<string>();
      for (const [k, e] of this.tabla) if (c === "todas" || this.faseDe(k) === c) e.herr.forEach((h) => ns.add(h));
      if (c === "todas") funcs.forEach((f) => ns.add(f.nombre));
      return { paso: c, aviso: "Lista sin esquemas: para ver los parámetros, pide el paso concreto con paso(<código>) "
        + "o la herramienta con paso(<nombre de la herramienta>).", herramientas: conResumen(ns) };
    }
    let fichas: string[], filas: string[], herr: Set<string>;
    if (GRUPOS[c]) {
      const g = GRUPOS[c];
      fichas = [...g.fichas]; filas = [g.fila]; herr = new Set(g.herr);
      // 27 dic 2026: y el apartado del anexo del programa con la misma ancla (K#cometas en SAS, I#cometas en Siril)
      const fa = join(this.guia, this.anexo);
      if (g.ancla && existsSync(fa) && readFileSync(fa, "utf-8").includes(`<a id="${g.ancla}"></a>`))
        fichas.push(`${this.anexo}#${g.ancla}`);
    }
    else {
      const d = c.startsWith("NL") ? "no-lineal" : "lineal";
      const n = String(Number(c.replace(/\D/g, ""))).padStart(2, "0");
      let nombres: string[] = [];
      try { nombres = readdirSync(join(this.guia, d)).filter((x) => x.startsWith(`${n}-`) && x.endsWith(".md")).sort(); } catch { /* sin carpeta */ }
      fichas = nombres.map((x) => `${d}/${x}`);
      filas = this.tabla.get(c)?.filas ?? [];
      herr = this.tabla.get(c)?.herr ?? new Set();
    }
    let texto = "";
    for (const rel of fichas) texto += `=== guia/${rel} ===\n${leerFicha(this.guia, rel)}\n`;
    if (texto.length > MAX_FICHA) texto = texto.slice(0, MAX_FICHA) + "…";
    return {
      paso: c,
      fila_del_anexo: filas.join("\n") || "(este paso no tiene herramienta propia: la ficha, con las de siempre)",
      ficha: texto || "(sin ficha)",
      herramientas_del_paso: conEsquema([...herr].filter((h) => !this.siempre.has(h))),
      herramientas_de_siempre: deSiempre,
      uso: "Lanza cada herramienta con ejecutar(funcion='<nombre>', args={…}). Los parámetros de las de siempre, con paso('siempre').",
    };
  }
}

// --- Validación de argumentos contra el esquema del manifiesto (JSON Schema sencillo) --------------------------

type Esquema = { type?: string | string[]; properties?: Record<string, Esquema>; required?: string[]; enum?: unknown[];
  items?: Esquema; additionalProperties?: unknown; minimum?: number; maximum?: number };

function tipoDe(v: unknown): string {
  if (v === null) return "null";
  if (Array.isArray(v)) return "array";
  if (typeof v === "number") return Number.isInteger(v) ? "integer" : "number";
  return typeof v;
}

function encaja(v: unknown, tipo: string): boolean {
  const t = tipoDe(v);
  return t === tipo || (tipo === "number" && t === "integer");
}

export function validar(args: unknown, esquema: Esquema, ruta = "args"): string[] {
  const err: string[] = [];
  const tipos = esquema.type ? (Array.isArray(esquema.type) ? esquema.type : [esquema.type]) : [];
  if (tipos.length && !tipos.some((t) => encaja(args, t))) return [`${ruta}: debe ser ${tipos.join(" o ")}, no ${tipoDe(args)}`];
  if (esquema.enum && !esquema.enum.some((e) => JSON.stringify(e) === JSON.stringify(args)))
    err.push(`${ruta}: valor no permitido ${JSON.stringify(args)}; vale ${esquema.enum.map((e) => JSON.stringify(e)).join(", ")}`);
  if (typeof args === "number") {
    if (esquema.minimum != null && args < esquema.minimum) err.push(`${ruta}: mínimo ${esquema.minimum}`);
    if (esquema.maximum != null && args > esquema.maximum) err.push(`${ruta}: máximo ${esquema.maximum}`);
  }
  if (tipoDe(args) === "object") {
    const o = args as Record<string, unknown>;
    for (const r of esquema.required ?? []) if (!(r in o)) err.push(`${ruta}.${r}: falta (obligatorio)`);
    if (esquema.properties) for (const [k, v] of Object.entries(o)) {
      const sub = esquema.properties[k];
      if (!sub) { if (esquema.additionalProperties === false || ruta === "args") err.push(`${ruta}.${k}: parámetro desconocido; valen ${Object.keys(esquema.properties).join(", ") || "(ninguno)"}`); }
      else err.push(...validar(v, sub, `${ruta}.${k}`));
    }
  }
  if (Array.isArray(args) && esquema.items) args.forEach((x, i) => err.push(...validar(x, esquema.items!, `${ruta}[${i}]`)));
  return err;
}

// --- Instrucciones de conexión (19 dic 2026) ------------------------------------------------------------------
// Resumen de las reglas de guia/SKILL.md que el servidor manda al conectarse (campo instructions de MCP): con el
// modo por pasos, Claude Desktop no necesita la skill subida; la ficha de cada paso llega con paso(). Se genera al
// arrancar desde SKILL.md (no al compilar), así que nunca se queda atrás de la guía. *_INSTRUCCIONES=0 las quita.
const APARTADOS_INSTRUCCIONES = ["Principio", "Reglas", "Imágenes e ids", "Siguiente paso", "Entorno"];

export function instrucciones(guia: string, programa: string): string {
  let t: string;
  try { t = readFileSync(join(guia, "SKILL.md"), "utf-8").replace(/\r\n/g, "\n"); } catch { return ""; }
  t = t.replace(/^---\n[\s\S]*?\n---\n/, "");
  const partes = t.split(/^(?=## )/m);
  const elegidas = partes.filter((p) => APARTADOS_INSTRUCCIONES.some((a) => p.startsWith(`## ${a}`)));
  const cuerpo = elegidas.join("\n").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1").replace(/\n{3,}/g, "\n\n").trim();
  return `Guía de procesado de astrofotografía (skill astro-procesado) para ${programa}: resumen de las reglas de `
    + "guia/SKILL.md. No hace falta cargar la skill: la ficha de cada paso, su fila del anexo y sus herramientas llegan con "
    + "paso(<código>) (L1…L17 lineal, NL1…NL11 no lineal, 'cometa'; paso('lineal') o paso('no_lineal') listan la fase), y "
    + "cada herramienta se lanza con ejecutar(funcion, args). Empieza por paso('L1'). Lo que no sepas del equipo o de "
    + "los gustos del usuario (perfil), pregúntaselo.\n\n" + cuerpo;
}
