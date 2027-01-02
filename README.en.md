# AstroPilot: astrophotography agent for Siril and Seti Astro Suite Pro

*Español: ver [README.md](README.md).*

> [!WARNING]
> **The PixInsight part has been withdrawn** (PiAstroPilot, PiAstroPilot Lite and their MCP server).
> The PCL License 3.0 (section 4.d) does not allow an external agent to run functions in PixInsight, and Pleiades Astrophoto has confirmed that it grants no exceptions. There will be no further versions or support. AstroPilot carries on with Siril and Seti Astro Suite Pro.

It runs on **Windows** and, as an untested beta, on **[Linux](instalar/LINUX.en.md)**. This project lets an AI assistant process deep-sky astrophotographs in Siril and SASpro **working with you**: you decide and supervise, the AI runs, measures and proposes.

It includes these parts:

- **[SirilAstroPilot](siril/README.md)** (`siril/`): the assistant for **Siril**, with a chat inside the program and an MCP server. See [SirilAstroPilot](#sirilastropilot).
- **[SetiAstroPilot](sas/README.md)** (`sas/`): the assistant for **Seti Astro Suite Pro (SASpro)**, with a chat inside the program and an MCP server. See [SetiAstroPilot](#setiastropilot).
- **DSPX** (`dspx/`, beta): DSPX ships its own MCP server; the installer registers it, sets up the scripts and prepares the guide for Claude. See [DSPX](#dspx-beta).
- **Processing guide** (`guia/`): a detailed manual, in Spanish, that Claude loads as a *skill*. The assistant answers in the language you ask in (English or any other), even though the guide is in Spanish. It follows the workflow: 17 steps of the linear phase, 11 of the non-linear phase and appendices (quality checks, anti-patterns, workflows by object type, glossary, and the how-to for each program); each step is a file with the why, the parameters, the function that does it and the check to verify it. It is the main part: it gathers techniques, traps, starting values and quality checks learned in real processing sessions.

## Principle

**Stick to the data, invent nothing.** The guide requires confirming any faint structure before enhancing it, comparing each step with the untouched version, and measuring (ringing, burnt cores, stars) instead of trusting the eye alone.

## Quick install on Windows

The [installer](instalar/README.en.md) sets everything up with a single script (it speaks English or Spanish, following the Windows language; `-Idioma en` or `-Idioma es` to choose). If you don't have the repository yet, open PowerShell and paste:

```
& ([scriptblock]::Create((irm https://raw.githubusercontent.com/Az0te/astro-agente-repo/main/instalar/instalar.ps1).TrimStart([char]0xFEFF)))
```

If you already have it, double-click `instalar\Instalar.cmd`. The script:

- finds Siril, SASpro and DSPX;
- downloads or updates the repository in the folder you choose (with Git or the ZIP);
- checks Node.js and installs it with `winget` if missing;
- **guides you through installing the AI** you pick, one or several: **Claude** (the Claude Desktop app, which works with a free account, and Claude Code if you have a subscription), **Codex**, **local with Ollama** (it suggests a Qwen model based on your GPU memory) or **Gemini** (it opens the free key page and saves the key);
- sets up the MCP servers (DSPX's too) in Claude Desktop, Claude Code and Codex, the Siril scripts folder and the SASpro launchers.

Before touching a config file it keeps a `.antes-astropilot` copy, and `-Simular` shows what it would do without changing anything. Run it again later to update. Options and details in [`instalar/README.en.md`](instalar/README.en.md).

## Install on Linux (untested beta)

See the [instructions](instalar/LINUX.en.md).

## SirilAstroPilot

The assistant for **Siril** (`siril/`). It is a bridge written from scratch with sirilpy, plus a chat inside Siril. It works with a local Ollama model (e.g. Qwen), with Claude or with free APIs with a key (Gemini, OpenRouter; less reliable). It follows the common guide, with the Siril how-to in Annex I. The tools come from a whitelist and compare candidates at every step, from stacking to export.

1. Requirements: Siril 1.4.x (with Python and sirilpy), on Windows or Linux.
2. In Siril, Preferences > Scripts: add the `siril/puente` folder.
3. Launch **Scripts > SirilAstroPilot**: it starts the bridge and opens the chat.

Details and MCP setup (Claude Code, Codex) in [`siril/README.md`](siril/README.md) (Spanish).

## SetiAstroPilot

The assistant for **Seti Astro Suite Pro (SASpro)** (`sas/`). The bridge runs inside SASpro, which runs user scripts in its own process, and it comes with a chat like the Siril one: local AI, Claude, Codex or APIs with a key. It follows the common guide, with the SASpro how-to in Annex K and whitelisted tools that compare candidates at every step. Tested end to end in SASpro 1.24.2 with an M31 master.

1. Requirements: a recent Seti Astro Suite Pro (with the Scripts menu), and Node.js 18 or later if you use it through MCP from Claude Code or Codex.
2. In SASpro, **Scripts > Open Scripts Folder** (on Windows `%LOCALAPPDATA%\SASpro\scripts`, on Linux `~/.local/share/SASpro/scripts`): copy `sas/puente/SetiAstroPilot.py` and `sas/puente/SetiAstroPilot_Chat.py` there. If the repository is not in `~/astro-agente-repo`, set the `SETIASTROPILOT_REPO` variable.
3. Reload the scripts and launch **Workflows > Scripts > AstroPilot > SetiAstroPilot (chat)** (in SASpro 1.x, the Scripts > AstroPilot menu): it starts the bridge and opens the chat.

Details, tools and MCP setup in [`sas/README.md`](sas/README.md) (Spanish).

## DSPX (beta)

[DSPX](https://deepskycolors.com) (Deep Sky Colors, by Rogelio Bernal Andreo) ships **its own MCP server** (`DSPX.exe --mcp`), so there is no bridge of ours: Claude Desktop or Claude Code talk to DSPX directly and follow this guide, with the DSPX how-to in [Annex M](guia/anexos/M-dspx.md) (Spanish). You approve every change on DSPX cards.

1. Requirements: DSPX 1.0 Beta 58 or later, on Windows.
2. The [installer](#quick-install-on-windows) (or `instalar\Claude-MCP.cmd`) finds `DSPX.exe` and registers the `dspx-beta` server in Claude Desktop (also the Microsoft Store version), Claude Code and Codex, without touching the other servers.
3. Upload the guide to Claude: the installer leaves `astro-procesado.zip` in the repository folder. In Claude, *Customize > Skills > + > Create skill > Upload a skill* (with *Code execution and file creation* on in *Settings > Capabilities*; a free account works). DSPX needs it (its MCP does not send our rules); do it again when the guide is updated. The ZIP contains your `perfil.md`: do not share it.
4. In DSPX, *Edit > Preferences > Assistants (MCP)*: turn the connection on, set «Pictures of images» to *Ask* (otherwise the assistant cannot see previews) and add your image folders to the trusted ones (otherwise every open asks for a card).

Also in [`dspx/`](dspx/) (Spanish):

- `dspx/scripts/`: Python scripts for any image, with no fixed paths or coordinates. They find the sky and the object themselves, and you tell them the type (`galaxia`, `nebulosa`, `oscura` for dark nebulae, or `cumulo`). Some run inside DSPX (gradient, stretch, enhancement and final candidates) and others outside (separation with StarX, StarNet2 and Deep Star Removal; noise; BlurX on stars only; measurements of the final). How to use each one: [Annex M, Scripts](guia/anexos/M-dspx.md#scripts). The installer copies the six files they need from `sas/herramientas/` into that folder.

Status: **beta**. The chain was tested end to end with an M31 HDR master (30 Dec 2026); the scripts were made general afterwards, and that version has been tested with simulated images (galaxy, nebula and cluster). In real DSPX only the gradient script has been tested, on a field with dark nebulae; the others are still to be tested. Known limits: StarX, NoiseX and StarNet2 cannot be run from DSPX scripts (they run outside, with `sas/herramientas/rc.py` and the StarNet2 command line); Deep Star Removal can eat small galaxies; there is no bulk approval (one card per step or per route), and DSPX has no chat or local AI of its own: for that, use [LM Studio](#dspx-with-a-local-ai-lm-studio).

### DSPX with a local AI (LM Studio)

LM Studio (0.3.17 or later) connects straight to DSPX's MCP server, with no Claude and without sending images to the internet. You need a model that can use tools and plenty of context: DSPX offers about 40 tools and the guide adds about 8,000 tokens.

1. In DSPX, turn on *Edit > Preferences > Assistants (MCP) > Let AI assistants connect to DSPX*.
2. In an LM Studio chat, click the hammer (*Integrations*), then **+**, and edit `mcp.json`. Use your own paths, with double backslashes:

```json
{
  "mcpServers": {
    "dspx-beta": {
      "command": "C:\\Users\\YOUR_USER\\AppData\\Local\\Programs\\DSPX Beta\\app\\DSPX.exe",
      "args": ["--mcp"]
    },
    "astropilot-dspx": {
      "command": "node",
      "args": ["C:\\path\\astro-agente-repo\\dspx\\mcp\\astropilot-dspx.mjs"]
    }
  }
}
```

3. Turn both on in the hammer menu, with DSPX open, and accept the connection in DSPX.
4. In a new chat: "Call empezar, look at the open image and tell me the first step".

`dspx-beta` is DSPX's own server. `astropilot-dspx` ([`dspx/mcp/`](dspx/mcp/astropilot-dspx.mjs), needs Node.js 18 or later) adds our guide (in Spanish) and three of the scripts:

| Tool | What it does |
|---|---|
| `empezar` | Gives the guide and the start of Annex M |
| `ficha` | Gives the sheet for a step (L1 to L17, NL1 to NL11), an annex or your `perfil.md`, if you have one |
| `lanzar_script` | Runs the gradient, stretch or enhancement candidates on a saved file, with no window |
| `trabajo` | Status, measurements and files of that script |

Status: the LM Studio connection works with real DSPX (Beta 61). With Qwen4-35B, the guide and the previews (`get_preview`) also reach the model. It sees in broad strokes: it gets the orientation and bright stars right but it can describe objects that are not there (in one test, two galaxies erased on purpose), so decide with measurements and your own eye. `lanzar_script` has only been tested with a simulated DSPX.

## Which AI to use and how to set it up

The Siril and SASpro chats follow the same guide with the model you choose. The [installer](#quick-install-on-windows) installs Claude, Codex, Ollama with its model or the Gemini key for you; below is how to do it by hand.

| AI | Cost | What you need | Where it works | Reliability with the guide |
|---|---|---|---|---|
| **Claude Desktop** (Anthropic, app) | **free** with a claude.ai account, **Sonnet** only, small quota | the app and the MCP servers in its settings (the installer does it) | Siril and SASpro by talking to Claude in the app (not in the chats) | the best, while the quota lasts |
| **Claude Code** (Anthropic) | subscription or paid API | Claude Code installed and signed in | chats and MCP | the best (the guide's reference) |
| **Codex** (OpenAI) | ChatGPT subscription or API | `npm install -g @openai/codex` and `codex login` | chats and MCP | good |
| **Local with Pyroclast** (Qwen4-35B-A3B, recommended) | free (non-commercial licence) | an AMD RDNA 3 card with 16–24 GB, 32–64 GB of RAM, an NVMe drive; built with Rust and ROCm 10.2 | chats (*Pyroclast* provider) | the best of the local setups tested; ~6,000 tok/s reading, 160–185 writing, sees the image, ~12 GB of VRAM |
| **Local with Strata** (Qwen4-35B-A3B, alternative) | free | an AMD RDNA 3 card with 16–24 GB, 32–64 GB of RAM and an NVMe drive | chats (*Strata* provider) | good; 128k context in ~11 GB of VRAM, slower and without seeing the image |
| **Local with Ollama** (e.g. Qwen) | free | a GPU with enough VRAM (about 16–24 GB for a 27–32B Qwen) | chats | good with the large models; nothing leaves your PC |
| **Gemini** (Google, API) | **free** with daily limits | a Google AI Studio key | chats | **lower**: for trying it out |
| **OpenRouter** (API) | free tier with limits | a key from their site | chats | **lower**; not tested in depth |

> **Free APIs are not as reliable as a local AI or the paid ones.** They let you try the assistant without a GPU or a subscription, but they choose worse and skip rules. In the 18 Nov 2026 test (IC 1396, Siril, "Hasta el final"), Gemini Flash-Lite did the whole linear part almost as in the reference processing, but in the non-linear part it left the nebula lavender, the stars almost gone and no contrast, and it made up timings in its report. Use them with **«Elegir yo»** (choose myself) ticked and check every step. Also, on free tiers the provider may use what you send (measurements and thumbnails of your images) to improve its models.

### Claude Desktop (free)

For those without a subscription: **Claude Code has no free plan** (typing `claude` in a terminal asks for a subscription or an API key), but the **Claude Desktop** app does work with a free claude.ai account and talks to Siril and SASpro through MCP.

1. Install [Claude Desktop](https://claude.ai/download) (on Linux, the official beta) and sign in (or use the [installer](#quick-install-on-windows), option 1, and answer that you have no subscription).
2. Register the servers in `%APPDATA%\Claude\claude_desktop_config.json` (on Linux, `~/.config/Claude/claude_desktop_config.json`; the installer does it, and `instalar\Claude-MCP.cmd` or `bash instalar/instalar.sh --solo-mcp` do only this step; both keep a `.antes-astropilot` backup):

   ```json
   {
     "mcpServers": {
       "sirilastropilot": { "command": "node", "args": ["C:/Users/<your_user>/astro-agente-repo/siril/mcp/dist/sirilastropilot-mcp.mjs"],
                            "env": { "SIRILASTROPILOT_COMPACTO": "1" } },
       "setiastropilot": { "command": "node", "args": ["C:/Users/<your_user>/astro-agente-repo/sas/mcp/dist/setiastropilot-mcp.mjs"],
                           "env": { "SETIASTROPILOT_COMPACTO": "1" } }
     }
   }
   ```

   Quit the app completely (also from the tray) and open it again.
3. With the free account, pick **Sonnet** in the app's model picker and use only that one.
4. Open the program (with the bridge running) before starting the conversation and ask for the step you want. **No need to add `SKILL.md`**: the MCP sends the rules on connect and each step's card with `paso()` (see [Token savings](#token-savings-with-the-mcp)).

> **The free quota is small and can run out halfway through a processing session**: every step sends measurements and thumbnails, and a full session uses many messages. When it runs out you have to wait a few hours. To work without interruptions, carry on with [Gemini](#gemini-free-with-a-key) (free with a key, less reliable) or [local Qwen](#local-with-ollama) if your graphics card can take it, or move to a subscription.

### Claude Code

1. Install [Claude Code](https://claude.com/claude-code) and sign in (Pro/Max subscription or API key).
2. **Siril/SASpro chats**: model *Claude (CLI)*. It can also be used from a terminal with the MCP (see `siril/README.md` and `sas/README.md`).

### Codex

1. `npm install -g @openai/codex`, then `codex login`.
2. **Siril/SASpro chats**: model *Codex (CLI)*. It can also be used from a terminal with the MCP (see `siril/README.md` and `sas/README.md`).

### Local with Ollama

1. Install [Ollama](https://ollama.com) and pull a model, e.g. `ollama pull qwen3:32b`.
2. **Siril/SASpro chats**: your Ollama models show up in the list.

### Recommended local model: Qwen4-35B-A3B with Pyroclast

This is the local setup that has worked best, measured on an AMD RX 7900 XTX (24 GB) with 64 GB of RAM on Windows (December 2026). The model is **Qwen4-35B-A3B UD-IQ4_XS** (Unsloth weights) with its **Q8_0** *engram* (PLE) table. It is served by **Pyroclast**, an engine for AMD cards that keeps only the most used experts on the card, reads prompts about 3 times faster than Strata, writes almost twice as fast and sees the real image. **Strata** stays as the alternative (less VRAM, already tested in full runs) and **Ollama** as the simplest option.

| Engine | Reads (tok/s) | Writes (tok/s) | Context | VRAM | RAM | Notes |
|---|---|---|---|---|---|---|
| **Pyroclast, `--reserve 13 --table disk`** (recommended) | **~5,300–6,100** | **160–185** | 128k (up to 264k) | ~12.4 GB | 20–22 GB | a 120k prompt in 20 s; sees the image; non-commercial licence |
| Pyroclast, `--reserve 4` | ~6,000 | ~210 | 128k | ~21.4 GB | 40–45 GB | fills the card and the RAM: only if you are not processing at the same time |
| **Strata, 4 GB expert cache** (alternative) | ~2,100 | 86–98 | **128k** | **~10.7 GB** | ~18 GB | uses the least VRAM; it describes the image on the CPU |
| Strata, automatic cache | — | ~115 (up to 150 at 40k) | 128k | ~21.7 GB | — | fills the card |
| llama-server ROCm (RDNA-FAST), all on the card | ~3,000 at 8k | 100–118 | 40k (spills at 64k) | ~22 GB | — | |
| Ollama (`qwen4` at 32k) | — | ~87 | 32k | — | — | the easiest to install |

#### Pyroclast

[Pyroclast](https://github.com/AlienTekOrigin/Pyroclast) is a HIP engine for Radeon cards. Its author lists it as tested on RDNA 3 (RX 7900 XTX, 7900 XT, 7800 XT) and on some RDNA 2 and 4 cards; here it has only been measured on the 7900 XTX. **Its licence is non-commercial.** It serves the same Qwen4 GGUF and the same *engram* table as Strata.

**Installing (Windows):** there is no binary; you build it once.
1. Install ROCm 10.2 for Windows (it is enough that `HIP_PATH`, set by its installer, exists) and [Rust](https://rustup.rs).
2. `git clone https://github.com/AlienTekOrigin/Pyroclast`, `cd Pyroclast` and `cargo build --release`. You get `target\release\pyroclast.exe`.
3. Tell the chat where the program, the model and the table are: the variables `PYROCLAST_EXE`, `PYROCLAST_GGUF` and `PYROCLAST_PLE` (and `PYROCLAST_ARGS` for other arguments), or `"pyroclast": {"exe", "gguf", "ple", "args"}` in `config.json`.

**Arguments:** `serve --model <gguf> --ple <engram> --port 8083 --reserve 13 --table disk`. `--reserve 13` keeps 13 GB of the card free for SASpro, StarNet or GraXpert; `--table disk` reads the table from disk (it needs an NVMe drive) and keeps RAM at 20–22 GB instead of 40–48, with almost no loss of speed.

**In the Siril or SASpro chat:** provider *Pyroclast (local, Qwen4)*, at `http://127.0.0.1:8083/v1` (another address: `PYROCLAST_URL`). When you pick it, the chat unloads Ollama and Strata and starts it without a window; it takes about 20 s to be ready. When you pick another provider, the chat closes it, because Pyroclast has no way to unload the model. It reasons at *high*, with temperature 1.0, top_p 0.95, top_k 20 and up to 8,192 tokens per answer. Output goes to `~/.sirilastropilot/pyroclast.log`.

**Integrated graphics:** if the PC has one, Pyroclast has to start with `HIP_VISIBLE_DEVICES=0`; if it sees the integrated GPU, it fails with error 719. The chat sets that variable for its own process only.

**Status:** connected and tested on 28 December 2026 (tools, images and the visual review). It has not done a full processing run yet; the reference run is the Strata one below.

#### Real vision

Pyroclast, and Ollama with a vision model, see the real image. Strata does not: it describes the image on the CPU and the model only gets that description. With real vision, the chat:

- in each comparison (*Candidatos*) sends the contact sheet of candidates at 800 px and asks the model to compare it by eye as well as by the metrics;
- before `exportarFinal` shows the preview of the result and asks for a check against a fixed list: gradient in corners or edges, red, green or magenta cast, few or dim stars, burnt or ringed core, faint signal not lifted, and blotches. If it sees a fault, it goes back once to the step that fixes it.

The metrics, the `no_cumple` flags and the `exportarFinal` checks still decide. It costs about 300–550 tokens per contact sheet and about 450 per preview (around 1 s with Pyroclast). `ASTROPILOT_VISTA=0` turns it off and `ASTROPILOT_VISTA_PX` changes the size.

#### Strata (alternative)

**Strata settings** (engine arguments):

- `--max-context 131072` and `--expert-cache 2520`: 128k context with 4 GB of experts on the card (one slot ≈ 1.6 MiB; 5040 = 8 GB, about 13.6 GB of VRAM and 103–114 tok/s). It writes 20 % slower than with the automatic cache but uses half the VRAM.
- **Q8_0** engram (PLE) table with `--ple-gguf <path>\Qwen4-35B-A3B-engram-Q8_0.gguf_file` and **`--ple-io direct`**: the table is read from disk instead of being loaded into RAM. Same speed, **Strata drops from 38 to 18 GB of RAM** and starts in 25 s instead of 57. Needs an NVMe drive. `--ple-io mmap` is almost the same, but its RAM grows with use.
- `--spec 2` (MTP with draft 2: ~80 % accepted), `--kv int8` and `--prefill 4096`.
- If the PC has integrated graphics, check that the config says `"gpu": 0`: the installer may pick the integrated GPU and the engine then fails to start.

**In the Siril or SASpro chat:** provider *Strata (local, Qwen4)*. It goes to `http://127.0.0.1:8080/v1` with nothing to set up (another address: `STRATA_URL` variable). When you pick it, the chat unloads the Ollama model and, if Strata is not running, starts it without a window using its config (`%LOCALAPPDATA%\Strata\strata-qwen4-35b-a3b-ud-iq4_xs.json`, on Linux `~/.local/share/Strata/…`; another one: `STRATA_CONFIG` variable; on Linux the server folder goes in `STRATA_CONTROL`); going back to Ollama makes Strata unload its model. The model, context and memory are set by that config, not by the chat. (Until 17 December 2026 this provider was *RDNA-FAST*, the llama-server on port 1234; it was removed because Strata works better.)

**Requirements with Strata:** with SASpro working at the same time, peak VRAM was 15.4 GB (Strata 10.7 + SASpro 2.1) and total RAM about 35 GB. It fits on a 16 GB card; with 32 GB of RAM it is very tight and needs a large page file (16 GB or more).

**Result with Strata:** M31 from start to finish in SASpro in 67 min, 93 calls, exported with no clipped blacks and well recombined stars (the `exportarFinal` and `recombinarEstrellas` guards made the model correct itself twice).

**Pitfalls:**
- Never two models loaded at once (the chat does it by itself when you switch provider; by hand, unload the Ollama model before starting Pyroclast, Strata or llama-server): the VRAM fills up and everything runs several times slower.
- With llama-server, `-b 2048 -ub 2048` batches read 5 % faster; 4096 or more spills the VRAM and reads at ~400 tok/s.

### Gemini (free, with a key)

1. Get a free key at [aistudio.google.com/apikey](https://aistudio.google.com/apikey) with your Google account, no card needed. **Do not share it or paste it into chats.**
2. **Siril and SASpro chats**: choose *Gemini Flash-Lite (API gratis, rápido)* and press **Key…** to paste it. It is stored only on your PC, as the user environment variable `GEMINI_API_KEY`.
3. **Flash-Lite** answers in seconds. **Flash** reasons somewhat better, but on the free tier it can take minutes per answer. If Google retires a model, the chats switch on their own to the one the API suggests.

To create the variable by hand: Start > "environment variables" > *Edit environment variables for your account* > **New**, with the name `GEMINI_API_KEY` and your key as the value.

### OpenRouter (free, with a key)

1. Get the key at [openrouter.ai/keys](https://openrouter.ai/keys).
2. **Siril and SASpro chats**: choose *OpenRouter (API)* and press **Key…**. It is stored in `OPENROUTER_API_KEY`.
3. Change the model with the `OPENROUTER_MODELO` variable, and for Gemini with `GEMINI_MODELO`. The OpenRouter model does not see the previews: it works from the measurements only.

## Token savings with the MCP

Since 19 Dec 2026 the MCP uses far fewer tokens by default. Measured in SASpro with the same M31 run (open, gradient candidates, stretch candidates, close), with identical results in all three modes ([comparison](pruebas/comparativa-tokens-2026-12-19.md), in Spanish):

| Mode | Fixed in every message | Context at the end |
|---|---:|---:|
| Old: long list of 86 tools + uploaded skill | ~44,400 tokens | ~73,200 |
| Full compact list + uploaded skill | ~32,700 | ~61,500 |
| Step by step, separate previews (`PLANCHA=0`) | ~600 | ~35,700 |
| **Step by step + preview sheet (default)** | **~600** | **~25,000** |

Previews in that run: 13,680 tokens separate (20 images) → 2,793 as sheets (2 images), −80 %. Overall, −66 % against the old way (≈ 24,970 tokens, counting the ~1,965-token rules summary sent on connect).

How it works:

- **Step by step.** With the program open the client only sees three tools: `estado`, `paso` and `ejecutar`. `paso('L9')` returns the step's card, its row of the annex and the step's tools with their parameters; `ejecutar(funcion, args)` runs them.
- **Instructions on connect.** The MCP sends a summary of the rules in `SKILL.md` (~2,000 tokens), so **Claude Desktop no longer needs the skill**. With both the Siril and SASpro MCPs configured, only the open program's MCP sends it; the other sends one line, and the rules come with `paso('reglas')`.
- **Depending on the open program.** With the program closed, its MCP only offers `estado` (~290 tokens).
- **Long jobs.** If the client restarts in the middle of a long tool, `estado(trabajo=<id>)` still collects the result (the bridge keeps the last 40 responses).
- **Previews in one sheet.** In a comparison the model receives **a single image** with the starting image and the 6 best candidates numbered (method, «RECOMENDADO», `no_cumple`; for gradients, the removed gradient too): in M31, 13,680 → 2,773 preview tokens (−80 %). The full-size separate previews are still saved on disk and listed in the JSON (`previa`, `previa_quita`, `previa_recorte`) for the dossier and the chat gallery; the model sees one in detail with `verPrevia` (in SASpro also `previa(candidato, rect)` for a new crop).

Variables in each MCP's `env` (prefix `SETIASTROPILOT_` for SASpro, `SIRILASTROPILOT_` for Siril):

| Variable | Default | What it does |
|---|---|---|
| (none) | — | Step by step, instructions on connect and only `estado` with the program closed. **Recommended.** |
| `COMPACTO=1` | off (the installer sets it in Claude Desktop) | Short tool descriptions. |
| `COMPLETO=1` | off | Whole tool list instead of `estado` + `paso` + `ejecutar` (the old way). |
| `SIEMPRE=1` | off | Whole list even with the program closed, and no instructions (used by the Siril and SASpro chats). |
| `INSTRUCCIONES=0` | on | No rules summary on connect (then add the skill). |
| `PLANCHA=0` | on | Separate previews (one image each) instead of the sheet. Also in the program's environment for its chat. |
| `IMAGENES=n` | 6 | With `PLANCHA=0`, how many candidates get a preview; 0 removes all previews (the sheet too). |

Example in `%APPDATA%\Claude\claude_desktop_config.json` (Linux: `~/.config/Claude/`; fully restart Claude Desktop afterwards):

```json
"setiastropilot": { "command": "node", "args": ["C:/Users/<your_user>/astro-agente-repo/sas/mcp/dist/setiastropilot-mcp.mjs"],
                    "env": { "SETIASTROPILOT_COMPACTO": "1", "SETIASTROPILOT_IMAGENES": "4" } }
```

To go back to the old way: `COMPLETO=1` and `INSTRUCCIONES=0`, and add `SKILL.md` to the conversation.

## Loading the guide in your agent

The Siril and SASpro chats load it on their own. If you use the MCP from another client:

1. The entry point is `guia/SKILL.md` (common core of rules and index, ~4,000 tokens; skill `astro-procesado`) together with the start-up section of the program's annex (Annex I for Siril, Annex K for SASpro); the rest is read step by step.
   - Claude: the `guia/` folder as a *skill* (not needed with the step-by-step MCP: see [Token savings](#token-savings-with-the-mcp)).
   - ChatGPT or another MCP client: [`guia/envolturas/chatgpt.md`](guia/envolturas/chatgpt.md).
   - Local model (Ollama): [`guia/envolturas/local.md`](guia/envolturas/local.md).
2. Copy `guia/perfil-ejemplo.md` to `guia/perfil.md` and fill it in with your equipment, your sky, your paths and your preferences. That file is excluded from Git.

## Known limitations

- The guide has been tested with an OSC camera (IMX571) and several filters (no filter, tri-band and dual band Hα/OIII, SII/OIII and SII/Hβ) and with a **monochrome camera and narrowband filters**: the Tarantula Nebula (KAF-11000 with a filter wheel, LRGB + 7–8.5 nm Hα, OIII and SII, SHO with stars from the RGB). For other equipment, its values are starting points.

## ⚠️ Security

The Siril and SASpro bridges do not run arbitrary code: they listen only on `127.0.0.1`, and each request carries a token (`~/.sirilastropilot/token` or `~/.setiastropilot/token`) and only the name of a whitelisted tool with its parameters. **No model writes or runs code.** Even so:

- do not share or sync the `~/.sirilastropilot` and `~/.setiastropilot` folders with cloud services;
- review what the AI does, especially before saving or overwriting files.

## How to contribute

What helps most right now is **data and results from other equipment, skies and object types**; no programming needed:

- **Test cases**: masters or crops of little-tested object types, with equipment, filter and camera.
- **Bugs** with the chat or console log.
- **Comparisons** of your manual processing against the assistant's, to calibrate thresholds.
- **Tests** with other AI models, GPUs, systems or smart telescopes.
- **Guide improvements** by *pull request*: always rules by **object type**, never for a specific object.

Open an [*issue*](https://github.com/Az0te/astro-agente-repo/issues/new/choose) with the matching template, or share ideas and results in [*Discussions*](https://github.com/Az0te/astro-agente-repo/discussions). Large files are better shared with a Drive or WeTransfer link. All the details are in [`CONTRIBUTING.md`](CONTRIBUTING.md#how-to-contribute). Contributions in English are welcome.

## Credits

- **Alain Escaffre**, [pixinsight-mcp](https://github.com/aescaffre/pixinsight-mcp) (MIT): design of the project's first bridge (withdrawn) and many ideas in the guide (quality gates, object taxonomy).
- **Jeff Henry**, [NOVA](https://github.com/measurethepixels/nova) (MIT): articles with measured evidence cited in the guide.
- The other sources are in [`guia/FUENTES.md`](guia/FUENTES.md).
- Project developed in collaboration with Claude (Anthropic) from real processing sessions, reviewed and tested by the author.

## Licences

- Code (`siril/`, `sas/`): **MIT**. Copyright (c) 2026 Rafael Vidal. See [`LICENSE`](LICENSE).
- Guide (`guia/`): **CC BY-SA 4.0**. See [`guia/LICENSE.md`](guia/LICENSE.md).

PixInsight is a trademark of Pleiades Astrophoto S.L. Claude is a trademark of Anthropic. This is an independent project, not affiliated with or endorsed by either company.

## Author

Rafael Vidal ([@Az0te](https://github.com/Az0te))
