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
| `huddidor/winproc.py` | Toolhelp process/module lookup (`find_pid`, `module_base`) and `open_readonly` (VM_READ + QUERY_LIMITED only). |
| `huddidor/memory.py` | `Game`: ReadProcessMemory reader + IL2CPP class/field lookup (`klass`, `fields`, `static`, `off`, `ptr`, `num`, `learn`). Has `handle` and `close()`. |
| `huddidor/il2cpp.py` | Parses `global-metadata.dat` + `GameAssembly.dll`; `build_index()` maps `Class -> method -> native VA`. |
| `huddidor/cache.py` | Builds/loads `cache/klass_slots.json`; rebuilt when `GameAssembly.dll` size changes. `ensure()`. |
| `huddidor/gamepath.py` | Finds the KORRIDOR install (running exe, Steam libraries, default paths). |
| `tests/` | `unittest` suite, one `test_<module>.py` per module. |
| `cache/` | Generated, git-ignored. |

## Conventions and gotchas

- Read-only: never add a write path. `tests/test_winproc.py` greps `huddidor/*.py` for banned
  write APIs (comments and docstrings included), so word docs around it accordingly.
- Windows only (ctypes `windll`, Win32 windows). Don't introduce POSIX assumptions.
- Keep discovery data-driven: offsets via `Game.off(cls, field)`; only shared IL2CPP layout
  constants are hardcoded.
- Separate pure logic from memory/UI so it stays unit-testable.
- Keep attribution to linygany1/korridor-helper in module docstrings and `NOTICE`.
- requirements.txt stays at the four packages above; do not add pymem.
