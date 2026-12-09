"""Biblioteca de espectros XP de SASpro en los dos formatos (9 dic 2026): DR3 guarda zlib(float32[n]) y DR4 (SASpro
2.2.0) «XPH1» zlib(b"XPH1" + escala float32 + float16[n] de flujo/escala). _xp_local tiene que leer los dos y avisar de
lo que descarta en vez de perderlo en silencio. Ficheros sintéticos en una carpeta temporal.
Uso: python sas/pruebas/xp_dr4.py"""
import sqlite3
import sys
import tempfile
import zlib
from pathlib import Path

import numpy as np

AQUI = Path(__file__).resolve().parent
sys.path[:0] = [str(AQUI.parent / "herramientas"), str(AQUI / "falso")]
import sas_falso  # noqa: E402,F401
import herramientas  # noqa: E402,F401  (primero: color_espectral se importa desde herramientas)
import color_espectral as CE  # noqa: E402

N = 343


def espectro(t):
    wl = (336 + 2 * np.arange(N)) * 1e-9
    return (1e-15 / (wl ** 5 * (np.exp(1.4388e-2 / (wl * t)) - 1)) * 1e-30).astype(np.float32)


def blob_dr3(f):
    return zlib.compress(np.asarray(f, "<f4").tobytes())


def blob_dr4(f):
    e = np.float32(np.abs(f).max())
    return zlib.compress(b"XPH1" + np.array([e], "<f4").tobytes() + (f / e).astype("<f2").tobytes())


def biblioteca(ruta, nombre, filas, meta_extra=()):
    c = sqlite3.connect(ruta / nombre)
    c.execute("create table metadata (key text, value text)")
    c.executemany("insert into metadata values (?, ?)", [("wavelength_start", "336"), ("wavelength_step", "2"),
                                                          ("n_wavelengths", str(N)), *meta_extra])
    c.execute("create table sources (source_id integer, ra real, dec real, phot_g_mean_mag real, bp_rp real)")
    c.execute("create table spectra (source_id integer, flux_compressed blob)")
    for i, (ra, de, g, bprp, blob) in enumerate(filas):
        c.execute("insert into sources values (?, ?, ?, ?, ?)", (i, ra, de, g, bprp))
        c.execute("insert into spectra values (?, ?)", (i, blob))
    c.commit()
    c.close()


def main():
    f1, f2 = espectro(5800), espectro(4200)
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        biblioteca(t, "gaia_xp_lt8.sqlite", [(10.0, 20.0, 7.5, 0.8, blob_dr3(f1))])
        biblioteca(t, "gaia_xp_8_10.sqlite", [(10.01, 20.01, 9.0, 1.4, blob_dr4(f2)),
                                              (10.02, 20.0, 9.5, 1.0, b"basura")],
                   [("flux_encoding", "xph1"), ("gaia_release", "DR4")])
        CE.SAS_XP = t
        avisos = []
        r = CE._xp_local(10.0, 20.0, 0.1, 15, 0, avisos)
        assert len(r) == 2, r
        por_g = {round(x[2], 1): x[5][1] for x in r}
        assert np.allclose(por_g[7.5], f1, rtol=0, atol=0), "DR3 cambia"
        err = np.abs(por_g[9.0] - f2) / f2.max()
        assert err.max() < 1e-3, err.max()
        assert any("1 de 2 descartados" in a and "DR4" in a for a in avisos), avisos
        print(f"OK DR3 exacto; DR4 error relativo máx {err.max():.1e}; aviso: {avisos[0]}")
        # Una biblioteca rota no tumba la consulta: se avisa y sigue.
        (t / "gaia_xp_10_12.sqlite").write_bytes(b"no es sqlite")
        avisos = []
        r = CE._xp_local(10.0, 20.0, 0.1, 15, 0, avisos)
        assert len(r) == 2 and any("no pude leer gaia_xp_10_12" in a for a in avisos), avisos
        print("OK fichero roto avisado")


if __name__ == "__main__":
    main()
