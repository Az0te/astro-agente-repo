# Plugins for DSPX

*Español: [README.md](README.md).*

Plugins with their own window for [DSPX](https://deepskycolors.com). They need no AI and none of the rest of AstroPilot.

## Range mask (`mascara_por_rango.py`, 0.1.0, beta)

![Plugin window](mascara_por_rango.jpg)

*Made-up image, with the plugin running outside DSPX.*

Builds a mask by luminosity, by colour or by both, and applies it to the image with one button. The window is in Spanish.

> **Beta, not tested in DSPX.** So far it has only been tested with the stand-in module that ships with DSPX. What is still unconfirmed in the real program is **Aplicar como máscara** (apply as mask). If that step fails, the mask opens as a new image and you set it with *Mask > Select Mask*.

### Install

**Only the plugin**, without downloading the repository. Open PowerShell and paste:

```
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/dspx/plugins/instalar-plugins.ps1).TrimStart([char]0xFEFF)))
```

**With the repository downloaded**, double-click `dspx\plugins\Instalar-Plugins.cmd`. The [main installer](../../instalar/README.en.md) also copies it if it finds DSPX.

Both put it in `Documents\DSPX Scripts`. The first time, in DSPX: **Scripts panel > Add Folder...** and pick that folder. DSPX asks you to confirm, because scripts in an added folder then run without asking.

To try it without installing: **Scripts > Run Script File...** and pick `mascara_por_rango.py`.

To update, install again. If you had edited the plugin, your version is kept next to it with the `.antes-astropilot` extension. To uninstall, delete the file from the folder.

### Use

1. Open an image in DSPX and launch the plugin.
2. Tick **Luminosidad** (luminosity), **Color**, or both. With both, only what meets the two is selected.
3. Adjust each bar:
   - the handles on top are the start and end of the range;
   - the triangles below soften the edge;
   - dragging the bar itself moves the whole range.
4. Press **Aplicar como máscara** (apply as mask) or **Crear solo la imagen de la máscara** (only create the mask image).

The selection shows in green while you drag, inside the plugin window. There is also:

- **Click on the image**: centres the ticked ranges on that point. **Right click**: 100 % view or whole image.
- **Quick buttons**: shadows, midtones and highlights, from less (1) to more restrictive (3), and eight colours.
- **Saturación mínima** (minimum saturation): leaves greys out when selecting by colour.
- **Suavizar máscara** (blur mask) and **Invertir** (invert).
- **Imagen lineal** (linear image): stretches the image only to read it. Ticked by itself if the image is dark.

### Requirements and limits

- DSPX with script API 0.3 or later. The installer is for Windows.
- The Python DSPX uses needs `numpy` and `tkinter`. If `tkinter` is missing, the plugin says so.
- It does not use the network or write files.
- The DSPX API cannot create masks directly. To apply one, the plugin copies the mask onto the image for a moment, converts it with `ToneMask` and restores the original pixels.
- DSPX requires an active licence or trial to create the mask.
