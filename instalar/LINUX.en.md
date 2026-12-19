# Install on Linux (untested beta)

*Español: [LINUX.md](LINUX.md).*

> [!CAUTION]
> **Untested beta.** The installer and Linux support have only been tested in a simulated environment, without real Siril, SASpro or Claude Desktop. It may fail. If you try it, tell us what happens in an [issue](https://github.com/Az0te/astro-agente-repo/issues). Nothing changes on Windows.

**Before you start**, install with your distribution's package manager:

- **Siril 1.4.x** (package, Flatpak `org.siril.Siril` or AppImage) and/or **Seti Astro Suite Pro**. Open them once and close them, so they create their settings.
- **Node.js 18 or later**, **git** and **curl**. For example, Ubuntu/Debian: `sudo apt install nodejs git curl`; Fedora: `sudo dnf install nodejs git curl`; Arch: `sudo pacman -S nodejs git curl`.

**Steps:**

1. Close Siril and SASpro: Siril saves its settings on exit and would undo the change.
2. Open a terminal and paste:

   ```
   curl -fsSL https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/instalar/instalar.sh | bash
   ```

   If you already have the repository, go into its folder and run `bash instalar/instalar.sh`. Add `--simular` to see what it would do without changing anything.
3. The script asks for the repository folder (default `~/astro-agente-repo`) and whether to install **Claude Code** (paid) and **Ollama** (free local AI; uses ROCm on AMD). Then it:
   - registers the MCP servers in Claude Desktop (`~/.config/Claude/claude_desktop_config.json`), Claude Code and Codex;
   - adds `siril/puente` to Siril's script folders (`~/.config/siril/config.*.ini`);
   - copies the SASpro launchers to `~/.local/share/SASpro/scripts`;
   - creates `guia/perfil.md` for your equipment.

   Before touching a config file it keeps a `.antes-astropilot` copy.
4. If the repository is not in `~/astro-agente-repo`, **log out and back in** so SASpro sees the `SETIASTROPILOT_REPO` variable.
5. **Claude Desktop** (optional): install the [Linux beta](https://claude.com/download), open it and run `bash instalar/instalar.sh --solo-mcp` again.
6. Open Siril and launch **Scripts > SirilAstroPilot**. In SASpro, go to **Workflows > Scripts > Reload Scripts** and launch **AstroPilot > SetiAstroPilot (chat)**.

**External programs** (optional): GraXpert, StarNet2, RC Astro CLI and ASTAP are found by themselves in `/opt`, `/usr/local`, `~/Applications`, `~/.local/bin`, `~/bin` and `~`. If they are elsewhere, put their path in `~/.sirilastropilot/config.json`, for example:

```json
{ "graxpert": "/opt/GraXpert/GraXpert-linux", "starnet2": "/opt/starnet2/starnet2", "rcastro": "/opt/rc-astro/rc-astro" }
```

**Differences from Windows:** no voice dictation (reading answers aloud uses `spd-say`). The local AI panel reads the GPU via sysfs (AMD) or `nvidia-smi`. Strata is looked for in `~/.local/share/Strata/control`, or in another folder with the `STRATA_CONTROL` variable. Installer options in [`instalar/README.en.md`](README.en.md#linux).
