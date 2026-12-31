# /// script
# requires-python = ">=3.9"
#
# [tool.dspx]
# name = "Mascara por Rango"
# description = "Crea una mascara por rango de luminosidad y/o de color con barras de cuatro tiradores y vista previa en tiempo real, y la aplica a la imagen con un boton. No cambia los pixeles de la imagen."
# category = "Masks"
# version = "0.1.0"
# api = ">=0.3"
# runs-on = "image"
# mask = "own"
# ///
"""Máscara por rango para DSPX.

Abre una ventana con dos barras: una de negro a blanco (luminosidad) y otra de
arcoíris (color). Cada barra tiene inicio y final del rango, y dos tiradores
exteriores que suavizan el borde. Blanco en la máscara = zona seleccionada.

Solo necesita numpy y tkinter. No usa la red ni escribe archivos.
La API de DSPX no permite crear máscaras directamente, así que para aplicarla se
copia la máscara un momento en la imagen de trabajo, el proceso ToneMask la
convierte en máscara sin modificarla (rojo elevado a 1) y se deshace la copia.
"""
import math

import numpy as np

import dspx

LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
STRIP = 512                       # filas por bloque a resolución completa
OVERLAY = np.array([0.1, 1.0, 0.2], dtype=np.float32)   # verde: casi no aparece en el cielo

# nombre, (borde inicial, inicio, final, borde final)
LUM_PRESETS = {
    "Sombras": [(0, 0, 25, 75), (0, 0, 15, 50), (0, 0, 5, 30)],
    "Medios": [(0, 30, 70, 100), (20, 40, 60, 80), (35, 45, 55, 65)],
    "Luces": [(25, 75, 100, 100), (50, 85, 100, 100), (70, 95, 100, 100)],
}
# nombre, color del botón, tono central, semiancho del rango, semiancho con borde
COLOR_PRESETS = [
    ("Rojo", "#ff2020", 0, 15, 45), ("Naranja", "#ff9020", 30, 10, 25),
    ("Amarillo", "#ffff30", 60, 15, 45), ("Verde", "#30ff30", 120, 15, 45),
    ("Cian", "#30ffff", 180, 15, 45), ("Azul", "#3050ff", 240, 15, 45),
    ("Púrpura", "#a040ff", 275, 10, 25), ("Magenta", "#ff30ff", 300, 15, 45),
]


# ---------------------------------------------------------------- cálculo

def trapezoid(values, r):
    """Peso 0..1: 0 fuera de r[0]..r[3], 1 entre r[1] y r[2], rampas entre medias."""
    a, b, c, d = (float(v) for v in r)
    out = ((values >= a) & (values <= d)).astype(np.float32)
    if b > a:
        out *= np.clip((values - a) / (b - a), 0, 1)
    if d > c:
        out *= np.clip((d - values) / (d - c), 0, 1)
    return out


def hue_weight(hue, r):
    """Como trapezoid, pero en un círculo de 360 grados."""
    a = float(r[0])
    return trapezoid(np.mod(hue - a, 360.0), [v - a for v in r])


def hue_saturation(rgb):
    r, g, b = rgb
    high = rgb.max(axis=0)
    delta = high - rgb.min(axis=0)
    safe = np.where(delta > 0, delta, 1)
    hue = np.where(high == r, np.mod((g - b) / safe, 6),
                   np.where(high == g, (b - r) / safe + 2, (r - g) / safe + 4)) * 60
    sat = np.where(high > 0, delta / np.where(high > 0, high, 1), 0)
    return np.where(delta > 0, hue, 0).astype(np.float32), sat.astype(np.float32)


def clean(pixels):
    return np.clip(np.nan_to_num(pixels, nan=0.0, posinf=1.0, neginf=0.0), 0, 1)


def stretch_params(pixels):
    """Estirado automático enlazado: (negro, medio tono)."""
    step = max(1, int(math.sqrt(pixels.shape[1] * pixels.shape[2] / 1e6)))
    s = clean(pixels[:, ::step, ::step]).reshape(pixels.shape[0], -1)
    med = np.median(s, axis=1)
    mad = np.median(np.abs(s - med[:, None]), axis=1) * 1.4826
    black = float(np.clip(np.mean(med - 2.8 * mad), 0, 0.98))
    x = float(np.clip((np.mean(med) - black) / (1 - black), 1e-6, 1))
    t = 0.25
    return black, float(np.clip(x * (t - 1) / ((2 * t - 1) * x - t), 1e-6, 1 - 1e-6))


def stretch(pixels, params):
    if params is None:
        return pixels
    black, m = params
    x = np.clip((pixels - black) / (1 - black), 0, 1)
    return ((m - 1) * x / ((2 * m - 1) * x - m)).astype(np.float32)


class Features:
    """Luminosidad, tono y saturación de una imagen ya estirada."""

    def __init__(self, rgb):
        if rgb.shape[0] == 3:
            self.lum = np.tensordot(LUMA, rgb, axes=1) * 100
            self.hue, self.sat = hue_saturation(rgb)
        else:
            self.lum, self.hue, self.sat = rgb[0] * 100, None, None


def make_mask(f, s):
    m = np.ones(f.lum.shape, np.float32)
    if s["use_lum"]:
        m *= trapezoid(f.lum, s["lum"])
    if s["use_hue"] and f.hue is not None:
        m *= hue_weight(f.hue, s["hue"])
        low = s["min_sat"] / 100.0
        if low > 0:       # borde suave: de la mitad del mínimo al mínimo
            m *= np.clip((f.sat - low / 2) / (low / 2), 0, 1)
    return m


def _convolve(a, kernel):
    r = len(kernel) // 2
    p = np.pad(a, ((r, r), (0, 0)), mode="edge")
    out = np.zeros_like(a)
    for i, k in enumerate(kernel):
        out += np.float32(k) * p[i:i + a.shape[0]]
    return out


def _box(a, r):
    p = np.pad(a, ((r + 1, r), (0, 0)), mode="edge").astype(np.float64)
    c = np.cumsum(p, axis=0)
    return ((c[2 * r + 1:] - c[:-2 * r - 1]) / (2 * r + 1)).astype(np.float32)


def blur(a, sigma):
    if sigma < 0.2:
        return a
    for _ in range(2):            # columnas y luego filas
        if sigma < 4:
            r = int(math.ceil(3 * sigma))
            k = np.exp(-0.5 * (np.arange(-r, r + 1) / sigma) ** 2)
            a = _convolve(a, k / k.sum())
        else:                     # tres medias móviles aproximan la gaussiana
            r = max(1, int(round((math.sqrt(4 * sigma * sigma + 1) - 1) / 2)))
            for _ in range(3):
                a = _box(a, r)
        a = np.ascontiguousarray(a.T)
    return np.clip(a, 0, 1)


def finish(m, s, scale=1.0):
    m = blur(m, s["blur"] * scale)
    return 1 - m if s["invert"] else m


def full_mask(pixels, s, params):
    h, w = pixels.shape[1:]
    out = np.empty((h, w), np.float32)
    for y in range(0, h, STRIP):
        out[y:y + STRIP] = make_mask(Features(stretch(clean(pixels[:, y:y + STRIP]), params)), s)
        dspx.progress(0.7 * min(1, (y + STRIP) / h), "Calculando la máscara")
    out = finish(out, s)
    dspx.progress_reset()
    return out


# ---------------------------------------------------------------- salida a DSPX

def new_mask_image(img, mask):
    made = dspx.new(mask.shape[1], mask.shape[0], 1)
    made.write(mask[None])
    dspx.add_image(made, (img.name or "imagen") + "_rango")


def attach_mask(img, pixels, mask):
    """Aplica `mask` como máscara de la imagen. Los píxeles quedan como estaban."""
    dspx.checkpoint("Mascara por Rango")
    try:
        img.write(np.broadcast_to(mask, pixels.shape).copy())
        result = dspx.run("ToneMask", source="Red", readFrom="Data", kind="Lights", steps=1,
                          smoothness=0.0, invert=False, setAsMask=True)
        if not result.new_images:
            raise dspx.Error("ToneMask no creo ninguna mascara")
    finally:
        restore(img, pixels)


def restore(img, pixels):
    """Vuelve a la imagen original y lo comprueba."""
    try:
        for _ in range(2):        # el punto de ToneMask y el nuestro
            dspx.undo()
            if np.array_equal(img.pixels(), pixels, equal_nan=True):
                return
    except dspx.Error:
        pass
    img.write(pixels)


# ---------------------------------------------------------------- ventana

def run_window(img, pixels):
    import tkinter as tk
    from tkinter import ttk

    color = pixels.shape[0] == 3
    params = stretch_params(pixels)
    linear = float(np.median(clean(pixels[:, ::8, ::8]))) < 0.05

    root = tk.Tk()
    root.title("Máscara por rango - " + (img.name or "imagen"))
    root.configure(bg="#2b2b2b")
    style = ttk.Style(root)
    style.theme_use("clam")
    style.configure(".", background="#2b2b2b", foreground="#e6e6e6", font=("Segoe UI", 10))
    style.configure("TButton", background="#444444", padding=4)
    style.map("TButton", background=[("active", "#5a5a5a")])
    for kind in ("TCheckbutton", "TRadiobutton"):
        style.map(kind, background=[("active", "#3a3a3a")])
    style.configure("Main.TButton", background="#2f6fb0", font=("Segoe UI", 11, "bold"))
    style.map("Main.TButton", background=[("active", "#3f86cf")])

    def photo(rgb8):
        h, w = rgb8.shape[:2]
        return tk.PhotoImage(master=root, format="PPM",
                             data=b"P6 %d %d 255\n" % (w, h) + rgb8.tobytes())

    class RangeBar(tk.Canvas):
        W, PAD, TOP, H = 380, 12, 16, 26

        def __init__(self, parent, values, lo, hi, gradient, circular, changed):
            super().__init__(parent, width=self.W + 2 * self.PAD, height=self.TOP + self.H + 18,
                             bg="#2b2b2b", highlightthickness=0, cursor="hand2")
            self.v, self.lo, self.hi = [float(x) for x in values], lo, hi
            self.circular, self.changed, self.grab = circular, changed, None
            self.xs = lo + (np.arange(self.W) + 0.5) / self.W * (hi - lo)
            self.img = photo(np.repeat(gradient(self.xs)[None], self.H, axis=0))
            self.create_image(self.PAD, self.TOP, image=self.img, anchor="nw")
            self.bind("<Button-1>", self.press)
            self.bind("<B1-Motion>", self.drag)
            self.draw()

        def x_of(self, v):
            span = self.hi - self.lo
            if self.circular:
                v = (v - self.lo) % span + self.lo
            return self.PAD + (v - self.lo) / span * self.W

        def draw(self):
            self.delete("h")
            w = hue_weight(self.xs, self.v) if self.circular else trapezoid(self.xs, self.v)
            base = self.TOP + self.H
            pts = [c for i, k in enumerate(w) for c in (self.PAD + i, base - 1 - float(k) * (self.H - 3))]
            self.create_line(*pts, fill="black", width=4, tags="h")
            self.create_line(*pts, fill="white", width=2, tags="h")
            for i in (1, 2):      # inicio y final: arriba
                x = self.x_of(self.v[i])
                self.create_rectangle(x - 4, 1, x + 4, self.TOP - 1, fill="#ffffff", outline="#000000", tags="h")
            for i in (0, 3):      # bordes suaves: abajo
                x = self.x_of(self.v[i])
                self.create_polygon(x, base + 1, x - 6, base + 13, x + 6, base + 13,
                                    fill="#c8c8c8", outline="#000000", tags="h")

        def press(self, e):
            if e.y < self.TOP or e.y > self.TOP + self.H:
                pair = (1, 2) if e.y < self.TOP else (0, 3)
                d = [abs(self.x_of(self.v[i]) - e.x) for i in pair]
                if d[0] == d[1] or abs(d[0] - d[1]) < 1:
                    self.grab = pair[0] if e.x < self.x_of(self.v[pair[0]]) else pair[1]
                else:
                    self.grab = pair[int(np.argmin(d))]
                if min(d) > 14:
                    self.grab = None
            else:
                self.grab = "all"
            self.last = e.x

        def drag(self, e):
            if self.grab is None:
                return
            step = (e.x - self.last) / self.W * (self.hi - self.lo)
            self.last = e.x
            self.move(self.grab, step)
            self.draw()
            self.changed()

        def move(self, which, step):
            a, b, c, d = self.v
            if which == "all":
                if not self.circular:
                    step = min(max(step, self.lo - a), self.hi - d)
                self.v = [x + step for x in self.v]
                return
            low, high = (d - 360, a + 360) if self.circular else (self.lo, self.hi)
            if which == 0:
                a = min(max(a + step, low), b)
            elif which == 1:
                edge = b - a      # el borde suave acompaña al inicio
                b = min(max(b + step, low), c)
                a = max(b - edge, low)
            elif which == 2:
                edge = d - c
                c = max(min(c + step, high), b)
                d = min(c + edge, high)
            else:
                d = max(min(d + step, high), c)
            self.v = [a, b, c, d]

        def set(self, values):
            self.v = [float(x) for x in values]
            self.draw()
            self.changed()

    # -- estado
    use_lum, use_hue = tk.BooleanVar(value=True), tk.BooleanVar(value=False)
    invert, as_linear = tk.BooleanVar(value=False), tk.BooleanVar(value=linear)
    min_sat, blur_px = tk.DoubleVar(value=10), tk.DoubleVar(value=0)
    view = tk.StringVar(value="color")
    state = {"job": None, "center": None, "photo": None, "origin": (0, 0), "scale": 1.0, "action": None}

    max_w = max(320, min(1200, root.winfo_screenwidth() - 520))
    max_h = max(320, min(900, root.winfo_screenheight() - 180))
    h, w = pixels.shape[1:]
    fit = min(1.0, max_w / w, max_h / h)
    shown_w, shown_h = max(1, int(w * fit)), max(1, int(h * fit))

    left = ttk.Frame(root)
    left.grid(row=0, column=0, padx=(10, 6), pady=10, sticky="n")
    picture = tk.Canvas(left, width=shown_w, height=shown_h, bg="#1c1c1c", highlightthickness=0, cursor="crosshair")
    picture.pack()
    ttk.Label(left, text="Clic: centra el rango en ese punto.   Clic derecho: ver al 100 % / imagen entera."
              ).pack(anchor="w", pady=(6, 0))

    def settings():
        return {"use_lum": use_lum.get(), "use_hue": use_hue.get() and color, "lum": lum_bar.v,
                "hue": hue_bar.v if hue_bar else (0, 0, 0, 0), "min_sat": min_sat.get(),
                "blur": blur_px.get(), "invert": invert.get()}

    def load_view():
        """Prepara los píxeles que se ven: la imagen entera reducida o un recorte al 100 %."""
        if state["center"] is None:
            k = max(1, int(1 / fit))
            hh, ww = h // k * k, w // k * k
            small = clean(pixels[:, :hh, :ww]).reshape(-1, hh // k, k, ww // k, k).mean(axis=(2, 4))
            iy = np.minimum((np.arange(shown_h) + 0.5) * small.shape[1] / shown_h, small.shape[1] - 1).astype(int)
            ix = np.minimum((np.arange(shown_w) + 0.5) * small.shape[2] / shown_w, small.shape[2] - 1).astype(int)
            part = small[:, iy][:, :, ix]
            state["origin"], state["scale"] = (0, 0), fit
        else:
            cx, cy = state["center"]
            x0 = int(min(max(cx - shown_w // 2, 0), w - shown_w))
            y0 = int(min(max(cy - shown_h // 2, 0), h - shown_h))
            part = clean(pixels[:, y0:y0 + shown_h, x0:x0 + shown_w])
            state["origin"], state["scale"] = (x0, y0), 1.0
        rgb = stretch(part.astype(np.float32), params if as_linear.get() else None)
        state["features"] = Features(rgb)
        state["rgb"] = np.moveaxis(np.broadcast_to(rgb, (3,) + rgb.shape[1:]), 0, 2)
        refresh()

    def refresh(*_):
        if state["job"] is None:
            state["job"] = root.after(15, render)

    def render():
        state["job"] = None
        s = settings()
        rgb = state["rgb"]
        mode = view.get()
        m = finish(make_mask(state["features"], s), s, state["scale"])[..., None]
        if mode == "color":
            rgb = rgb * (1 - 0.65 * m) + OVERLAY * (0.65 * m)
        elif mode == "mask":
            rgb = np.repeat(m, 3, axis=2)
        state["photo"] = photo((np.clip(rgb, 0, 1) * 255 + 0.5).astype(np.uint8))
        picture.delete("all")
        picture.create_image(0, 0, image=state["photo"], anchor="nw")
        lum_text.set("%d / %d      %d / %d" % tuple(round(v) for v in lum_bar.v))
        if hue_bar:
            hue_text.set("%d° / %d°      %d° / %d°" % tuple(round(v) % 360 for v in hue_bar.v))
        info.set("Seleccionado: %.1f %%" % (100 * float(m.mean())))

    def pick(e):
        f = state["features"]
        y, x = min(max(e.y, 0), shown_h - 1), min(max(e.x, 0), shown_w - 1)
        area = (slice(max(0, y - 2), y + 3), slice(max(0, x - 2), x + 3))
        if use_lum.get():
            v = float(np.mean(f.lum[area]))
            lum_bar.set([max(0, v - 20), max(0, v - 8), min(100, v + 8), min(100, v + 20)])
        if use_hue.get() and color:
            a = np.radians(f.hue[area])
            t = math.degrees(math.atan2(float((np.sin(a) * f.sat[area]).sum()),
                                        float((np.cos(a) * f.sat[area]).sum())))
            hue_bar.set([t - 40, t - 15, t + 15, t + 40])

    def zoom(e):
        if fit >= 1:
            return
        state["center"] = None if state["center"] else (e.x / fit, e.y / fit)
        load_view()

    picture.bind("<Button-1>", pick)
    picture.bind("<Button-3>", zoom)
    picture.bind("<Button-2>", zoom)

    # -- controles
    side = ttk.Frame(root)
    side.grid(row=0, column=1, padx=(6, 12), pady=10, sticky="n")
    info, lum_text, hue_text = tk.StringVar(), tk.StringVar(), tk.StringVar()

    def section(text, var, enabled=True):
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(10, 2))
        box = ttk.Checkbutton(row, text=text, variable=var, command=refresh)
        box.pack(side="left")
        if not enabled:
            box.state(["disabled"])
        return row

    def gray(xs):
        return np.repeat((xs / 100 * 255).astype(np.uint8)[:, None], 3, axis=1)

    def rainbow(xs):
        k = np.mod(np.array([5, 3, 1])[None] + xs[:, None] / 60, 6)
        return (np.clip(1 - np.clip(np.minimum(k, 4 - k), 0, 1), 0, 1) * 255).astype(np.uint8)

    ttk.Label(section("Luminosidad", use_lum), textvariable=lum_text).pack(side="right")
    lum_bar = RangeBar(side, (50, 70, 100, 100), 0, 100, gray, False, refresh)
    lum_bar.pack()

    def use_lum_preset(values):
        use_lum.set(True)
        lum_bar.set(values)

    row = ttk.Frame(side)
    row.pack(fill="x")
    for name, levels in LUM_PRESETS.items():
        ttk.Label(row, text=name).pack(side="left", padx=(4, 2))
        for i, values in enumerate(levels):
            ttk.Button(row, text=str(i + 1), width=2,
                       command=lambda v=values: use_lum_preset(v)).pack(side="left", padx=1)

    hue_bar = None
    ttk.Label(section("Color" if color else "Color (la imagen es en blanco y negro)", use_hue, color),
              textvariable=hue_text).pack(side="right")
    if color:
        hue_bar = RangeBar(side, (-45, -15, 15, 45), -180, 180, rainbow, True, refresh)
        hue_bar.pack()

        def use_color_preset(center, inner, outer):
            use_hue.set(True)
            hue_bar.set((center - outer, center - inner, center + inner, center + outer))

        row = ttk.Frame(side)
        row.pack(fill="x")
        for name, paint, c, a, b in COLOR_PRESETS:
            chip = tk.Canvas(row, width=42, height=34, bg="#2b2b2b", highlightthickness=0, cursor="hand2")
            chip.create_oval(12, 1, 30, 19, fill=paint, outline="#ffffff")
            chip.create_text(21, 27, text=name, fill="#cccccc", font=("Segoe UI", 7))
            chip.bind("<Button-1>", lambda e, c=c, a=a, b=b: use_color_preset(c, a, b))
            chip.pack(side="left", padx=2)

    def slider(text, var, high, unit):
        row = ttk.Frame(side)
        row.pack(fill="x", pady=(8, 0))
        ttk.Label(row, text=text, width=19).pack(side="left")
        value = ttk.Label(row, width=6, anchor="e")
        value.pack(side="right")

        def moved(*_):
            value.configure(text="%.0f %s" % (var.get(), unit))
            refresh()
        ttk.Scale(row, from_=0, to=high, variable=var, command=moved).pack(side="left", fill="x", expand=True)
        value.configure(text="%.0f %s" % (var.get(), unit))

    if color:
        slider("Saturación mínima", min_sat, 100, "%")
    slider("Suavizar máscara", blur_px, 50, "px")

    row = ttk.Frame(side)
    row.pack(fill="x", pady=(10, 0))
    ttk.Checkbutton(row, text="Invertir", variable=invert, command=refresh).pack(side="left")
    ttk.Checkbutton(row, text="Imagen lineal (estirar para leerla)", variable=as_linear,
                    command=load_view).pack(side="left", padx=12)

    row = ttk.Frame(side)
    row.pack(fill="x", pady=(10, 0))
    ttk.Label(row, text="Ver:").pack(side="left")
    for text, value in (("Selección en verde", "color"), ("Máscara", "mask"), ("Imagen", "image")):
        ttk.Radiobutton(row, text=text, value=value, variable=view, command=refresh).pack(side="left", padx=4)
    ttk.Label(side, textvariable=info).pack(anchor="w", pady=(8, 0))

    def choose(action):
        state["action"] = action
        state["settings"] = settings()
        state["params"] = params if as_linear.get() else None
        root.destroy()

    ttk.Button(side, text="Aplicar como máscara", style="Main.TButton",
               command=lambda: choose("attach")).pack(fill="x", pady=(12, 4))
    ttk.Button(side, text="Crear solo la imagen de la máscara",
               command=lambda: choose("image")).pack(fill="x", pady=2)
    ttk.Button(side, text="Cancelar", command=root.destroy).pack(fill="x", pady=2)

    root.resizable(False, False)
    load_view()
    root.mainloop()
    return state["action"], state.get("settings"), state.get("params")


def main():
    img = dspx.image()
    pixels = img.pixels()
    try:
        action, s, params = run_window(img, pixels)
    except ImportError:
        dspx.message("Este script necesita tkinter y el Python de DSPX elegido no lo trae.", kind="error")
        return
    if action is None:
        dspx.log("Máscara por rango: cancelado, no se ha cambiado nada.")
        return
    mask = full_mask(pixels, s, params)
    try:
        if action == "attach":
            attach_mask(img, pixels, mask)
            dspx.log("Máscara por rango: máscara aplicada a la imagen.")
        else:
            new_mask_image(img, mask)
            dspx.log("Máscara por rango: la máscara se abre como imagen nueva.")
    except dspx.LicenseError:
        dspx.message("DSPX necesita una licencia o prueba activa para crear la máscara.", kind="warning")
    except dspx.ProcessError as error:
        dspx.log("No se pudo aplicar la máscara: %s" % error, "warning")
        new_mask_image(img, mask)
        dspx.message("No se pudo aplicar sola. La máscara se abre como imagen nueva: "
                     "ponla con Mask > Select Mask.", kind="warning")


main()
