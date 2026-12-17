"""Bordes de M31 con Qwen4 (17 dic 2026): revisarRecorte bien, pero luego alineó los masters originales y siguió con
ellos; gradienteCandidatos avisó (AVISO_RECORTE) y aun así aplicó un candidato: franjas del drizzle azules en la final.
- alinearMasters (_cobertura_comun) quita las franjas con más ruido (menos subs) de cada lado, en SAS y en Siril.
- aplicarCandidato se niega con un candidato marcado aviso_recorte, salvo forzar.
Uso: python sas/pruebas/recorte_alineado.py"""
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso as F  # noqa: E402
import herramientas as H  # noqa: E402
import multicapa as MC  # noqa: E402

fallos = []
rng = np.random.default_rng(5)
a = (0.02 + rng.normal(0, 0.002, (3, 2000, 3000))).astype(np.float32)
a[:, -96:, :] = 0.02 + rng.normal(0, 0.004, (3, 96, 3000))      # franja de abajo con la mitad de subs (ruido ×2)
a[:, :, :40] = 0.02 + rng.normal(0, 0.004, (3, 2000, 40))        # y 40 px a la izquierda
b = (0.02 + rng.normal(0, 0.002, (3, 2000, 3000))).astype(np.float32)
cob = MC._cobertura_comun([a, b], (0, 0, 3000, 2000))
if not cob or not (96 <= cob["abajo"] <= 128 and 40 <= cob["izquierda"] <= 80 and cob["arriba"] <= 16 and cob["derecha"] <= 16):
    fallos.append(f"SAS _cobertura_comun: {cob} (esperado abajo 96–128, izquierda 40–80, resto ≤ 16)")
# Tercer cuadrado: borde fino de 12 px un 3 % más oscuro que el cielo (como el marco que deja BXT), sin más ruido.
import debil  # noqa: E402
fin = (0.02 + rng.normal(0, 0.002, (3, 1200, 1600))).astype(np.float32)
fin[:, :, :12] *= 0.97
fin[:, -6:, :] *= 1.03
bf = debil.borde_fino(fin)
if not (10 <= bf["izquierda"] <= 14 and 5 <= bf["abajo"] <= 8 and bf["derecha"] <= 2 and bf["arriba"] <= 2):
    fallos.append(f"borde_fino: {bf} (esperado izquierda ~12, abajo ~6, resto ~0)")
limpio = debil.borde_fino((0.02 + rng.normal(0, 0.002, (3, 1200, 1600))).astype(np.float32))
if max(limpio.values()) > 2:
    fallos.append(f"borde_fino en ruido limpio: {limpio}")
# Final estirada: marco de 14 px un 25 % más oscuro a la izquierda se recorta; una caída suave del 25 % en 300 px a la
# derecha no es marco: no se recorta (el aviso de gradiente sale con casos como Sonnet M31, verde −25 % en 60+ px).
est = (0.04 + rng.normal(0, 0.004, (3, 1200, 1600))).astype(np.float32)
est[:, :, :14] *= 0.75
est[:, :, -300:] *= np.linspace(1.0, 0.75, 300, dtype=np.float32)
mf = debil.marco_final(est)
if not (14 <= mf["quitado_px"]["izquierda"] <= 18 and mf["quitado_px"]["derecha"] == 0):
    fallos.append(f"marco_final: {mf}")
np.save(AQUI / "_cob_a.npy", a); np.save(AQUI / "_cob_b.npy", b)
SIRIL_PY = Path.home() / "AppData/Local/siril/venv/Scripts/python.exe"
if SIRIL_PY.exists():
    cod = ("import sys,json,numpy as np;sys.path[:0]=[r'%s',r'%s'];import herramientas,multicapa as MC;"
           "a=np.load(r'%s');b=np.load(r'%s');print(json.dumps(MC._cobertura_comun([a,b],(0,0,3000,2000))))"
           % (AQUI.parent.parent / "siril/herramientas", AQUI.parent.parent / "siril/pruebas/falso",
              AQUI / "_cob_a.npy", AQUI / "_cob_b.npy"))
    out = subprocess.run([str(SIRIL_PY), "-c", cod], capture_output=True, text=True, encoding="utf-8")
    try:
        cs = json.loads(out.stdout.strip().splitlines()[-1])
        if cs != cob:
            fallos.append(f"Siril _cobertura_comun {cs} distinto de SAS {cob}")
    except Exception:
        fallos.append("Siril _cobertura_comun: " + (out.stderr or out.stdout)[-300:])
for f in ("_cob_a.npy", "_cob_b.npy"):
    (AQUI / f).unlink(missing_ok=True)

# aplicarCandidato con aviso_recorte
img = np.clip(0.02 + rng.normal(0, 0.002, (3, 120, 160)), 0, 1).astype(np.float32)
app = F.App(); ctx = F.Ctx(app)
app.doc_manager.open_array(np.moveaxis(img, 0, -1), {}, "M31")
d = H._doc(ctx, "M31")
datos = {"nombre": "prueba gradiente", "uid": d.uid, "huella_base": H.M.huella(d.image), "aviso_recorte": "bordes"}
cid = H._guardar_candidato("gradiente", 990, np.moveaxis(img * 0.9, 0, -1), datos)
try:
    H.aplicarCandidato(ctx, cid, vista="M31")
    fallos.append("aplicarCandidato aplicó un gradiente con aviso_recorte")
except RuntimeError as e:
    if "AVISO_RECORTE" not in str(e):
        fallos.append(f"se negó por otra cosa: {e}")
try:
    H.aplicarCandidato(ctx, cid, vista="M31", forzar=True)
except Exception as e:
    fallos.append(f"con forzar no aplicó: {e}")
for ext in (".json", ".npy"):
    (H.TRABAJO / f"{cid}{ext}").unlink(missing_ok=True)
print("cobertura:", cob, "| fino:", bf, "| limpio:", limpio)
print("FALLOS:", "; ".join(fallos) if fallos else "ninguno")
print("OK" if not fallos else "MAL")
sys.exit(1 if fallos else 0)
