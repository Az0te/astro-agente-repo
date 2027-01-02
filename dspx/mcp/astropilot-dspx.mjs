#!/usr/bin/env node
// astropilot-dspx: da a un modelo local (LM Studio u otra app con MCP) la guía astro-procesado y los scripts de DSPX.
// Copyright (c) 2026-2027 Rafael Vidal. Licencia MIT. https://github.com/Az0te/astro-agente-repo
// Va junto al MCP de DSPX (DSPX.exe --mcp), que es el que toca las imágenes abiertas. Sin dependencias: solo Node 18+.
// Variables, todas opcionales: ASTROPILOT_REPO (por defecto, el repositorio donde está este fichero), DSPX_EXE (si DSPX no
// está en su carpeta habitual) y ASTROPILOT_PYTHON (otro Python para los scripts).
import { spawn } from "node:child_process";
import { cpSync, existsSync, mkdirSync, readFileSync, readdirSync, rmSync, statSync } from "node:fs";
import { homedir } from "node:os";
import { basename, dirname, extname, isAbsolute, join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";

const REPO = process.env.ASTROPILOT_REPO || resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
const PROGRAMAS = [process.env.LOCALAPPDATA && join(process.env.LOCALAPPDATA, "Programs"), process.env.ProgramFiles].filter(Boolean);
const DSPX = process.env.DSPX_EXE || PROGRAMAS.flatMap((p) => ["DSPX Beta", "DSPX"].map((d) => join(p, d, "app", "DSPX.exe"))).find(existsSync) || "";
const PYTHON = process.env.ASTROPILOT_PYTHON ?? "";
const GUIA = join(REPO, "guia");
const COPIA = join(process.env.ASTROPILOT_DATOS ?? join(homedir(), ".astropilot-dspx"), "scripts");
const TIPOS = ["galaxia", "nebulosa", "oscura", "cumulo"];

// Solo los scripts que funcionan con una imagen y sin ficheros intermedios de otros pasos.
const SCRIPTS = {
  gradiente_candidatos: { tipo: true, graxpert: true, que: "L9: compara modelos de gradiente sobre la lineal en color y guarda el recomendado" },
  estirado_candidatos: { tipo: true, que: "NL1: compara estirados sobre la lineal sin estrellas" },
  realces: { que: "NL5: compara contraste y saturación sobre la estirada sin estrellas" },
};

const leer = (r) => readFileSync(r, "utf8").replace(/^\uFEFF/, "").replace(/\r\n/g, "\n");

// ---------------------------------------------------------------- guía

function fichas() {
  const m = {};
  const poner = (carpeta, letra) => {
    for (const f of readdirSync(join(GUIA, carpeta)).sort()) {
      const n = /^(\d+|[A-Z])-.*\.md$/.exec(f);
      if (n) m[letra + (/\d/.test(n[1]) ? Number(n[1]) : n[1])] = join(GUIA, carpeta, f);
    }
  };
  if (existsSync(join(GUIA, "perfil.md"))) m.PERFIL = join(GUIA, "perfil.md");
  poner("lineal", "L"); poner("no-lineal", "NL"); poner("anexos", "ANEXO-");
  return m;
}

function empezar() {
  const skill = leer(join(GUIA, "SKILL.md")).replace(/^---\n[\s\S]*?\n---\n/, "").replace(/\n## Índice[\s\S]*$/, "\n")
    .replace(/\n## (Internet|Sesiones por fase)\n[\s\S]*?(?=\n## )/g, "");
  // Del anexo M sólo el arranque: los scripts y el ejemplo medido se piden con ficha("ANEXO-M"). Igual el perfil.
  const anexo = leer(join(GUIA, "anexos", "M-dspx.md"));
  const corte = anexo.indexOf('<a id="scripts">');
  const perfil = existsSync(join(GUIA, "perfil.md"));
  return [
    "# Cómo usar esta guía aquí",
    "- Trabajas en DSPX. Las imágenes abiertas se leen y se cambian solo con las herramientas de DSPX (list_images, get_image_statistics, run_process, run_candidates, get_preview...).",
    "- Antes de cada paso llama a ficha(codigo), por ejemplo ficha(\"L9\"), y lee solo esa. Los enlaces de la guía a otros ficheros se abren igual: anexo D = ficha(\"ANEXO-D\").",
    "- Nuestros scripts (" + Object.keys(SCRIPTS).join(", ") + ") se lanzan con lanzar_script y se recogen con trabajo. Trabajan sobre un archivo guardado, no sobre la imagen abierta: guarda antes una copia con save_image y abre el resultado con open_image.",
    "- Los demás scripts del anexo M y las herramientas de Siril, SASpro o internet no están disponibles aquí. Si un paso las necesita, dilo.",
    "- Para VER una imagen lineal: primero set_screen_stretch con mode auto_unlinked (solo cambia la pantalla, no los píxeles) y luego get_preview con stretch screen. Con stretch auto puede salir casi negra o azul. Los colores de esa previa no son reales: el color se juzga con medidas y tras la SPCC, ya con auto_linked. En una imagen ya estirada, set_screen_stretch con mode reset antes de la previa.",
    "- Mira la imagen con get_preview antes de empezar y después de los pasos importantes. Si no te llega ninguna imagen, dilo: nunca describas una que no has visto.",
    "- Mira antes de recordar. El nombre del archivo y lo que sabes del objeto NO prueban que algo esté en la imagen: puede estar borrado, recortado o fuera de campo. Antes de describirla llama a get_history: un CloneStamp o un recorte avisan de ello. Describe primero formas y posiciones sin nombres, y separa «veo» de «debería haber».",
    "- Comprueba con medidas cada objeto que digas ver, salvo el principal: pasa su posición a píxeles con el ancho y alto de list_images y pide get_image_statistics (channel 1, o 0 si es gris) de un cuadro de unos 120 px ahí y de cuatro iguales a su izquierda, derecha, arriba y abajo, a unos 200 px. Un objeto difuso tiene la mediana más alta que los CUATRO. Si no, responde «ahí no mido nada» y no lo describas. «No lo veo» es una respuesta correcta.",
    "- Usa la vista para orientación, gradientes claros y fallos evidentes. Para decidir, medidas; entre candidatos parecidos, enséñaselos al usuario y que elija.",
    "- Propón un solo cambio cada vez y espera con wait_job.",
    "- Ahorra contexto: no llames a get_guide (esta guía lo cubre), no repitas empezar ni una ficha ya leída, pide describe_process solo del proceso que vas a usar, una previa por paso, y responde breve.",
    ...(perfil ? ["- El usuario tiene un perfil (equipo, filtros, gustos): ficha(\"PERFIL\"). Léelo antes de calibrar el color y antes de los pasos estéticos."] : []),
    "", skill,
    "\n# ANEXO M: DSPX\n", corte > 0 ? anexo.slice(0, corte) : anexo,
  ].join("\n");
}

function ficha({ codigo }) {
  const m = fichas();
  const c = String(codigo ?? "").trim().toUpperCase().replace(/^ANEXO[\s_-]*/, "ANEXO-");
  const r = m[c] ?? m["ANEXO-" + c];
  if (!r) throw new Error(`No existe la ficha «${codigo}». Códigos: ${Object.keys(m).join(", ")}.`);
  return leer(r);
}

// ---------------------------------------------------------------- scripts

const trabajos = new Map();

// Copia propia sin tmp/: ahí quedan ficheros de otros objetos (objetivo.json, estirado.json) que cambiarían el resultado.
function prepararScripts() {
  const origen = join(REPO, "dspx", "scripts");
  rmSync(COPIA, { recursive: true, force: true });
  mkdirSync(COPIA, { recursive: true });
  for (const f of readdirSync(origen)) if (f.endsWith(".py")) cpSync(join(origen, f), join(COPIA, f));
  for (const f of ["cielo.py", "debil.py", "ghs.py", "halo.py", "medidas.py", "orton.py"])
    if (!existsSync(join(COPIA, f))) cpSync(join(REPO, "sas", "herramientas", f), join(COPIA, f));
}

async function lanzarScript(a) {
  const s = Object.hasOwn(SCRIPTS, a.script ?? "") ? SCRIPTS[a.script] : null;
  if (!s) throw new Error("script debe ser uno de: " + Object.keys(SCRIPTS).join(", "));
  if (s.tipo && !TIPOS.includes(a.tipo)) throw new Error("Falta tipo: " + TIPOS.join(", ") + ". Si no lo sabes, pregunta al usuario.");
  for (const k of ["imagen", "carpeta"]) if (!isAbsolute(String(a[k] ?? ""))) throw new Error(`${k} debe ser una ruta completa.`);
  if (!existsSync(a.imagen) || !statSync(a.imagen).isFile()) throw new Error("No existe el archivo " + a.imagen);
  if (![".xisf", ".fit", ".fits", ".fts", ".tif", ".tiff"].includes(extname(a.imagen).toLowerCase())) throw new Error("La imagen debe ser XISF, FITS o TIFF.");
  if (!existsSync(DSPX)) throw new Error("No encuentro DSPX.exe (variable DSPX_EXE).");
  if ([...trabajos.values()].some((t) => !t.fin)) throw new Error("Ya hay un script en marcha: recógelo con trabajo.");
  prepararScripts();
  const id = a.script + "_" + new Date().toISOString().replace(/\D/g, "").slice(0, 14);
  const carpeta = join(a.carpeta, id);
  mkdirSync(carpeta, { recursive: true });
  const prefijo = String(a.prefijo ?? basename(a.imagen, extname(a.imagen))).replace(/[^\p{L}\p{N}_-]+/gu, "_");
  const args = ["--run-script", join(COPIA, a.script + ".py"), ...(PYTHON ? ["--python", PYTHON] : []),
    "--file", a.imagen, "--work", carpeta, "--timeout", "7200", "--param", "prefijo=" + prefijo];
  if (s.tipo) args.push("--param", "tipo=" + a.tipo);
  if (s.graxpert) args.push("--param", "ventana=false", "--param", "configurar=false", "--param", "guardar=true",
    "--param", "graxpert=" + (a.graxpert !== false));
  const t = { id, carpeta, log: "", inicio: Date.now(), fin: 0, codigo: null };
  const p = spawn(DSPX, args, { windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
  const acabar = (c) => { if (!t.fin) { t.codigo = c; t.fin = Date.now(); } };
  for (const f of [p.stdout, p.stderr]) f.setEncoding("utf8").on("data", (d) => { t.log = (t.log + d).slice(-400000); });
  p.on("error", (e) => { t.log += "\n" + e.message; acabar(-1); });
  p.on("close", acabar);
  trabajos.set(id, t);
  return trabajo({ id, esperar_s: 20 });
}

async function trabajo({ id, esperar_s = 45 }) {
  const t = trabajos.get(id) ?? (id ? null : [...trabajos.values()].pop());
  if (!t) throw new Error("No hay ningún trabajo con ese id.");
  const hasta = Date.now() + 1000 * Math.min(50, Math.max(0, Number(esperar_s) || 0));
  while (!t.fin && Date.now() < hasta) await new Promise((r) => setTimeout(r, 250));
  const lineas = t.log.split(/\r?\n/).filter((l) => l.trim());
  const clave = lineas.filter((l) => /CANDIDATO|ELEGIDO|RECOMEND|RESUMEN|DSW_SCRIPT_RESULT|error|aviso|warning/i.test(l));
  return JSON.stringify({
    id: t.id, segundos: Math.round(((t.fin || Date.now()) - t.inicio) / 1000),
    estado: !t.fin ? "en marcha: vuelve a llamar a trabajo con este id" : t.codigo === 0 ? "terminado" : `falló (código ${t.codigo})`,
    carpeta: t.carpeta, archivos: readdirSync(t.carpeta).map((f) => join(t.carpeta, f)),
    log: (t.fin && t.codigo === 0 && clave.length ? clave : lineas.slice(-30)).join("\n").slice(-16000),
  }, null, 1);
}

// ---------------------------------------------------------------- MCP (JSON-RPC, una línea por mensaje)

const txt = (d) => ({ type: "string", description: d });
const HERRAMIENTAS = {
  empezar: { f: empezar, d: "Guía astro-procesado de AstroPilot para DSPX: reglas, orden de los pasos, y procesos de DSPX por paso. Llámala UNA vez, antes de cualquier otra herramienta, cuando se vaya a analizar o procesar una imagen.", p: {}, lee: true },
  ficha: { f: ficha, d: "Ficha detallada de un paso de la guía. Léela antes de hacer ese paso. Códigos: L1 a L17 (lineal), NL1 a NL11 (no lineal), ANEXO-B a ANEXO-M, y PERFIL (equipo y gustos del usuario).", p: { codigo: txt("Código, por ejemplo L9, NL1 o ANEXO-D") }, r: ["codigo"], lee: true },
  lanzar_script: { f: lanzarScript, d: "Lanza sin ventana un script de AstroPilot en DSPX que compara candidatos, los mide y guarda el elegido en una carpeta nueva. No cambia el archivo de partida. " + Object.entries(SCRIPTS).map(([k, v]) => `${k} = ${v.que}`).join(". ") + ".",
    p: { script: { type: "string", enum: Object.keys(SCRIPTS) }, imagen: txt("Ruta completa del archivo XISF, FITS o TIFF"), carpeta: txt("Ruta completa de la carpeta de trabajo; dentro se crea una nueva"),
      tipo: { type: "string", enum: TIPOS, description: "Tipo de objeto. Obligatorio en gradiente y estirado" }, graxpert: { type: "boolean", description: "Solo en gradiente: incluir GraXpert (por defecto sí)" }, prefijo: txt("Prefijo de los archivos (opcional)") }, r: ["script", "imagen", "carpeta"] },
  trabajo: { f: trabajo, d: "Estado, medidas y archivos de un script lanzado. Si sigue en marcha, vuelve a llamarla; no lances el script otra vez.", p: { id: txt("Id que dio lanzar_script"), esperar_s: { type: "number", description: "Segundos de espera, hasta 50" } }, r: ["id"], lee: true },
};

const enviar = (m) => process.stdout.write(JSON.stringify({ jsonrpc: "2.0", ...m }) + "\n");

async function atender(m) {
  if (m.id === undefined || !m.method) return;
  const ok = (result) => enviar({ id: m.id, result });
  if (m.method === "initialize") return ok({ protocolVersion: m.params?.protocolVersion ?? "2025-06-18", capabilities: { tools: {} },
    serverInfo: { name: "astropilot-dspx", version: "0.1.0" }, instructions: "Llama a empezar antes de analizar o procesar una imagen en DSPX." });
  if (m.method === "ping") return ok({});
  if (m.method === "tools/list") return ok({ tools: Object.entries(HERRAMIENTAS).map(([name, h]) => ({ name, description: h.d,
    inputSchema: { type: "object", properties: h.p, required: h.r ?? [] }, annotations: { readOnlyHint: !!h.lee } })) });
  if (m.method === "tools/call") {
    const h = Object.hasOwn(HERRAMIENTAS, m.params?.name ?? "") ? HERRAMIENTAS[m.params.name] : null;
    try {
      if (!h) throw new Error("Herramienta desconocida: " + m.params?.name);
      return ok({ content: [{ type: "text", text: await h.f(m.params.arguments ?? {}) }] });
    } catch (e) { return ok({ isError: true, content: [{ type: "text", text: "Error: " + e.message }] }); }
  }
  enviar({ id: m.id, error: { code: -32601, message: "Método no disponible: " + m.method } });
}

createInterface({ input: process.stdin }).on("line", (l) => {
  if (!l.trim()) return;
  let m;
  try { m = JSON.parse(l); } catch { return enviar({ id: null, error: { code: -32700, message: "JSON no válido" } }); }
  atender(m);
});
