# Huddidor - agent quick start

## What it is

A Windows-only Python mod for the game KORRIDOR (Unity, IL2CPP) that draws a player health HUD
over the game. It attaches to the running KORRIDOR.exe and only **reads** game memory; it never
modifies the game. No addresses are hardcoded: everything comes from game metadata + disassembly.
Reused code derives from linygany1/korridor-helper (via the sibling repo `C:\Code\korribrr`).
Spec and plan: `docs/superpowers/`.

## Run / test

Python 3.12 venv lives in `.venv\` (deps in `requirements.txt`: capstone, pefile, Pillow,
miniaudio). Always use `.venv\Scripts\python.exe`.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -t . -v   # full suite, no game needed
.venv\Scripts\python.exe -m unittest tests.test_winproc           # one module
```

`tests\run_tests.bat` is the double-click equivalent. Anything touching live memory can only be
verified by the user with the game running - say so rather than claiming it works. Unit tests use
fakes, never a real game process.

## Layout

| Path | Role |
|---|---|
| `huddidor.py` | Entry point: `main()`, `Context`, `poll_once()` (testable with fakes), reconnect (attach tried at most once a second while the game is absent) and warning-clear debounce. Same name as the `huddidor/` package, so tests load it by path. |
| `huddidor.bat` / `huddidor.ini` | Launcher (checks deps, runs `huddidor.py`) / user settings. |
| `huddidor/winproc.py` | Toolhelp process/module lookup (`find_pid`, `module_base`), `open_readonly` (VM_READ + QUERY_LIMITED only), `is_alive`, `pid_exe_name` (QUERY_LIMITED only). |
| `huddidor/memory.py` | `Game`: ReadProcessMemory reader + IL2CPP class/field lookup (`klass`, `fields`, `static`, `off`, `ptr`, `num`, `learn`). Has `handle` and `close()`. |
| `huddidor/il2cpp.py` | Parses `global-metadata.dat` + `GameAssembly.dll`; `build_index()` maps `Class -> method -> native VA`. |
| `huddidor/cache.py` | Builds/loads `cache/klass_slots.json`; rebuilt when `GameAssembly.dll` size changes. `ensure()`. |
| `huddidor/gamepath.py` | Finds the KORRIDOR install (running exe, Steam libraries, default paths). |
| `huddidor/live.py` | `Live`: reads run state (in_level, started, state, hp, stage, marks, teeth, boss). |
| `huddidor/maxhp.py` | `MaxHPReader`: recomputes `Player.MaxHP()` (PlayerSettings, bonuses, floored HPPerMark, giant mercenaries from `Player.mercenaryEffects`). Caches the settings pointer, so build a new one on every attach. |
| `huddidor/health.py` | Pure helpers: fraction, display max, state, text, visibility, combat. |
| `huddidor/controller.py` | `HudController`: state -> `HudState` + fire flag; `clear_warning`, `disconnect()`. |
| `huddidor/alert.py` | `LowHealthAlert` (threshold/rearm), settings validation, `play_sound`. |
| `huddidor/config.py` | `load_config(path) -> (Config, warnings)` for `huddidor.ini`. |
| `huddidor/trail.py` / `layout.py` | Damage trail model / HUD geometry (position presets, warning placement). |
| `huddidor/compose.py` | Pillow composition of HUD and warning images from `assets/`. |
| `huddidor/layered.py` | Click-through layered window wrapper. |
| `huddidor/overlay.py` | `Overlay` thread: follows the game window (`GameWindow`: title KORRIDOR *and* owner KORRIDOR.exe, cached), draws HUD and warning. |
| `tools/` | `prepare_assets.py` (asset prep, `--preview DIR`; `write_warning_previews`), `probe_maxhp.py` (compare max HP with the game). |
| `assets/` | Prepared HUD layers (`health_*.png`), `alert_glow.png`, font, sound; `assets/pngs/` are the source images. |
| `docs/previews/` | Rendered previews: HUD sheets and `warning_<w>x<h>.png` (MOVE! placement over the frame). |
| `tests/` | `unittest` suite, one `test_<module>.py` per module (`test_main.py` covers `huddidor.py`). |
| `cache/` | Generated, git-ignored. |
| `.gitattributes` | LF for text, CRLF kept in `*.bat` blobs (`-text`), PNG/OGG/TTF binary. |

## Conventions and gotchas

- Read-only: never add a write path. `tests/test_winproc.py` and `tests/test_main.py` grep `huddidor/**/*.py`, `tools/*.py`
  and `huddidor.py` for banned write APIs (comments and docstrings included), so word docs around it accordingly.
- Windows only (ctypes `windll`, Win32 windows). Don't introduce POSIX assumptions.
- Keep discovery data-driven: offsets via `Game.off(cls, field)`; only shared IL2CPP layout
  constants are hardcoded.
- Separate pure logic from memory/UI so it stays unit-testable.
- Keep attribution to linygany1/korridor-helper in module docstrings and `NOTICE`.
- requirements.txt stays at the four packages above; do not add pymem.
