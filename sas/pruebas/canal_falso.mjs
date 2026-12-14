// Canal de instancia única falso (14 dic 2026): hace de SASpro abierto para probar el arranque automático del puente
// sin SASpro. Escucha en una tubería propia (no la del SASpro real); al recibir {"kind":"run_script"} lanza
// puente_falso.py (como haría arranque_mcp.py dentro de SASpro) y contesta {"out"} y {"exit":0}.
// Uso: node sas/pruebas/canal_falso.mjs        (o MODO=antiguo: cierra sin contestar, como SASpro < 2.0;
//      MODO=ocupado: contesta {"exit":4})
// y en otra consola: SETIASTROPILOT_AUTOARRANQUE=1 SETIASTROPILOT_CANAL=<ruta que imprime> node sas/pruebas/prueba-mcp.mjs ping
import { spawn } from "node:child_process";
import { createServer } from "node:net";
import { dirname, join } from "node:path";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";

const AQUI = dirname(fileURLToPath(import.meta.url));
const RUTA = process.platform === "win32" ? "\\\\.\\pipe\\SetiAstroPilot-canal-falso" : join(tmpdir(), "SetiAstroPilot-canal-falso");
const MODO = process.env.MODO ?? "bien";
let puente = null;

createServer((s) => {
  let buf = "";
  s.setEncoding("utf-8");
  s.on("data", (d) => {
    buf += d;
    const n = buf.indexOf("\n");
    if (n < 0) return;
    const m = JSON.parse(buf.slice(0, n));
    console.log("orden:", JSON.stringify(m));
    if (MODO === "antiguo") return s.end();
    if (MODO === "ocupado") return s.end(JSON.stringify({ exit: 4 }) + "\n");
    if (m.kind !== "run_script") return s.end(JSON.stringify({ exit: 2 }) + "\n");
    if (!puente) {
      puente = spawn("python", [join(AQUI, "puente_falso.py")], { stdio: "inherit", env: { ...process.env, PYTHONIOENCODING: "utf-8" } });
      puente.on("exit", () => { puente = null; });
    }
    s.write(JSON.stringify({ out: `ejecutando ${m.path}\n` }) + "\n");
    setTimeout(() => s.end(JSON.stringify({ exit: 0 }) + "\n"), 300);
  });
}).listen(RUTA, () => console.log(`Canal falso en ${RUTA} (modo ${MODO}).`));

const salir = () => { puente?.kill(); process.exit(0); };
process.on("SIGINT", salir);
process.on("SIGTERM", salir);
