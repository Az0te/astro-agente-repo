# Instalación en Linux (beta sin probar)

*English: [LINUX.en.md](LINUX.en.md).*

> [!CAUTION]
> **Beta sin probar.** El instalador y el soporte de Linux se han probado solo en un entorno simulado, sin Siril, SASpro ni Claude Desktop reales. Puede fallar. Si lo pruebas, cuéntanos qué pasa en una [issue](https://github.com/Az0te/astro-agente-repo/issues). En Windows nada cambia.

**Antes de empezar**, instala con el gestor de paquetes de tu distribución:

- **Siril 1.4.x** (paquete, Flatpak `org.siril.Siril` o AppImage) y/o **Seti Astro Suite Pro**. Ábrelos una vez y ciérralos, para que creen su configuración.
- **Node.js 18 o superior**, **git** y **curl**. Por ejemplo, Ubuntu/Debian: `sudo apt install nodejs git curl`; Fedora: `sudo dnf install nodejs git curl`; Arch: `sudo pacman -S nodejs git curl`.

**Pasos:**

1. Cierra Siril y SASpro: Siril guarda su configuración al salir y borraría el cambio.
2. Abre una terminal y pega:

   ```
   curl -fsSL https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/instalar/instalar.sh | bash
   ```

   Si ya tienes el repositorio, entra en su carpeta y ejecuta `bash instalar/instalar.sh`. Para ver lo que haría sin cambiar nada, añade `--simular`.
3. El script pregunta la carpeta del repositorio (por defecto `~/astro-agente-repo`) y si quieres instalar **Claude Code** (de pago) y **Ollama** (IA local gratis; con AMD usa ROCm). Después:
   - registra los servidores MCP en Claude Desktop (`~/.config/Claude/claude_desktop_config.json`), Claude Code y Codex;
   - añade `siril/puente` a las carpetas de scripts de Siril (`~/.config/siril/config.*.ini`);
   - copia los lanzadores de SASpro a `~/.local/share/SASpro/scripts`;
   - crea `guia/perfil.md` para que pongas tu equipo.

   Antes de tocar un fichero de configuración guarda una copia `.antes-astropilot`.
4. Si el repositorio no está en `~/astro-agente-repo`, **cierra la sesión y vuelve a entrar**, para que SASpro vea la variable `SETIASTROPILOT_REPO`.
5. **Claude Desktop** (opcional): instala la [beta para Linux](https://claude.com/download), ábrela y vuelve a ejecutar `bash instalar/instalar.sh --solo-mcp`.
6. Abre Siril y lanza **Scripts > SirilAstroPilot**. En SASpro, ve a **Flujos de trabajo > Scripts > Reload Scripts** y lanza **AstroPilot > SetiAstroPilot (chat)**.

**Programas externos** (opcionales): GraXpert, StarNet2, RC Astro CLI y ASTAP se buscan solos en `/opt`, `/usr/local`, `~/Applications`, `~/.local/bin`, `~/bin` y `~`. Si están en otro sitio, pon su ruta en `~/.sirilastropilot/config.json`, por ejemplo:

```json
{ "graxpert": "/opt/GraXpert/GraXpert-linux", "starnet2": "/opt/starnet2/starnet2", "rcastro": "/opt/rc-astro/rc-astro" }
```

**Diferencias con Windows:** no hay dictado por voz (la lectura de respuestas usa `spd-say`). El panel de IA local lee la gráfica por sysfs (AMD) o `nvidia-smi`. Strata se busca en `~/.local/share/Strata/control`, o en otra carpeta con la variable `STRATA_CONTROL`. Opciones del instalador en [`instalar/README.md`](README.md#linux).
