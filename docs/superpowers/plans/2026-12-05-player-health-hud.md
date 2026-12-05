# Huddidor — Player Health HUD Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A standalone, read-only KORRIDOR mod that draws an infernal-shrine health frame (current HP fill, damage trail, threshold markers, HP text, danger glow) in the upper-center of the game, plus the ported KORRIBRR `MOVE!` low-health warning and sound.

**Architecture:** A main poll loop (`huddidor.py`, 20 Hz) attaches read-only to `KORRIDOR.exe`, reads run state + computes max HP, and feeds a pure `HudController` that decides visibility, run resets and alert firing; it publishes an immutable `HudState`. A daemon overlay thread pumps Win32 messages, owns the `DamageTrail` (pure, monotonic clock), composes the HUD with Pillow from cached, pre-resized layers, and pushes it to two per-pixel-alpha, click-through, no-activate layered windows (HUD + warning). No tkinter.

**Tech Stack:** Windows only, Python 3.12, ctypes (Win32), `capstone`, `pefile`, `Pillow`, `miniaudio`; stdlib `unittest`, `configparser`.

**Spec:** [docs/superpowers/specs/2026-12-05-player-health-hud.md](../specs/2026-12-05-player-health-hud.md)

**Reference repo:** `C:\Code\korribrr` (read its `CLAUDE.md`). Upstream: `C:\Code\KorridorGoBrr\korridor-helper` (`FORMULAS.md`, `data/catalog.json`).

## Key decisions already made (do not re-litigate)

1. **Max HP is computed, not read.** KORRIBRR has no max-HP reader (`korribrr/alert.py` uses the *peak HP seen this run*; the `stats.py`/`playerstats.py` described in its `CLAUDE.md`/`docs/memory_stats.md` were never committed). The game only exposes `Player.MaxHP()` as a static method, so Huddidor reruns its formula (upstream `FORMULAS.md`, `docs/memory_stats.md` §5):
   `MaxHP = (baseHP + T(maxHPPerLevel)*(stage+1) + max(1, baseHPPerMark + T(hpPerMark))*marks + 10*teeth) * max(1e-5, 1 + T(healthMultiplier)/100)`
   with BonusType indices `maxHPPerLevel=15`, `healthMultiplier=39`, `hpPerMark=60` (from upstream `catalog.json` enums). Displayed max is `max(formula, hp)` (the game's own HP wins when the formula is lower, as upstream `sim.py` does). If the formula's inputs are unreadable, fall back to the peak HP seen this run and print one warning.
2. **Read-only by construction.** `pymem` is dropped. The process is opened with `PROCESS_VM_READ | PROCESS_QUERY_LIMITED_INFORMATION` only, so writes are impossible. Process and module lookup use Toolhelp32 via ctypes.
3. **Rendering = Pillow + `UpdateLayeredWindow`** (the KORRIBRR `alert_window.py` technique) for both windows; tkinter's colour-key transparency can't preserve the PNGs' soft alpha.
4. **Damage trail lives on the overlay thread** (33 ms tick, smooth), but its logic is the pure `DamageTrail` class.
5. **Supplied PNG → project asset mapping:** `bar.png`→`health_frame.png`, `empty.png`→`health_empty.png`, `health.png`→`health_fill.png`, `glow.png`→`health_damage.png`. An extra generated `health_frame_fg.png` holds the frame ornaments that hang over the bar (skull banners, side banners, bottom crest) and is drawn above the fill.
6. **Rounding:** HP text shows `ceil(hp)` (never "0" while alive) and `round(max_hp)`; percentage is `floor(fraction*100)` so "50%" always means state Normal.
7. **States:** visible in `play, boss, pause, choosePermanentRune, cinematic`; combat (animations, alert firing) in `play, boss` only; hidden in menu (`in_level` false), `defeat`, `win`, unknown states.

## Global Constraints

- Read-only game memory access. No gameplay modifications. No game speed modifications. No gem or stat modifications.
- No configuration editor. No interactive overlay controls (no hotkeys besides Ctrl+C to quit).
- Overlay must be click-through (`WS_EX_TRANSPARENT | WS_EX_LAYERED`) and must not steal focus (`WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW`, `SWP_NOACTIVATE`).
- Avoid unnecessary dependencies: `requirements.txt` = `capstone>=5.0`, `pefile>=2023.2.7`, `Pillow>=10.0`, `miniaudio>=1.59`. Nothing else.
- Avoid recreating overlay windows or image assets each update; use `time.monotonic()` for all animation and warning timing.
- Windows only; ctypes `windll`; no POSIX assumptions.
- Must run independently of KORRIBRR and alongside it (own `cache/`, own windows, no shared files).
- Keep upstream attribution: derived modules carry a docstring line "Derived from linygany1/korridor-helper …" and a `NOTICE` file mirrors `C:\Code\korribrr\NOTICE`.
- Tests: `.venv\Scripts\python.exe -m unittest discover -s tests -t . -v`, no game needed, fakes only.

## Review Focus

1. **Formula max HP below live HP** (KORRIBRR's HP-per-mark write, a temporary effect, formula drift): expected — bar full, text shows `hp / hp (100%)`, never >100%. Pinned in Task 4 (`test_display_max_never_below_hp`) and Task 3.
2. **Garbage HP during scene loads** (NaN, negative, 1e30, `None`): expected — HUD hidden for that reading, no alert, no trail jump. Pinned in Task 6 (`test_invalid_hp_hides_and_does_not_fire`).
3. **Max HP grows mid-run** (HP gem, mark pickup) so the fraction drops with no damage taken: expected — trail syncs to the new fill, no fake orange "damage". Pinned in Task 5 (`test_max_change_syncs_without_trail`).
4. **Tiny / minimized / odd-aspect game window** (e.g. 320×200, 3440×1440): expected — no zero-sized images or exceptions; frame clamped to the client area. Pinned in Task 7 (`test_layout_tiny_client`, `test_layout_clamped_inside_client`).
5. **Game restart while HUD is up**: expected — HUD hides immediately, reconnects, new run starts with an armed alert and a reset trail. Pinned in Task 6 (`test_disconnect_hides_and_resets`).

---

## File Structure

| Path | Responsibility |
|---|---|
| `huddidor.py` | Entry point: config load, attach/reconnect loop, publishes `HudState`, plays sound, Ctrl+C shutdown. |
| `huddidor.ini` | User settings (spec §9 verbatim, with comments). |
| `huddidor.bat` | Double-click launcher (port of `korribrr/gobrr.bat`, runs `huddidor.py`). |
| `huddidor/winproc.py` | Read-only process + module lookup (Toolhelp32, `OpenProcess` with read rights). |
| `huddidor/memory.py` | `Game` reader, port of `korribrr/memory.py` using `winproc`; no write path. |
| `huddidor/il2cpp.py`, `cache.py`, `gamepath.py` | Copied from korribrr (`gamepath` switched to `winproc`). |
| `huddidor/live.py` | `Live.read()`: korribrr fields + `marks`, `teeth`. |
| `huddidor/maxhp.py` | Pure `compute_max_hp`; `MaxHPReader` resolves `PlayerSettings` + bonus totals. |
| `huddidor/health.py` | Pure: fraction, state classification, text formatting, visibility/combat predicates. |
| `huddidor/trail.py` | Pure `DamageTrail`. |
| `huddidor/alert.py` | Pure `LowHealthAlert`, `alert_alpha`, `play_sound` (ported). |
| `huddidor/controller.py` | Pure `HudController` + `HudState`: run tracking, visibility, alert decisions. |
| `huddidor/config.py` | INI load + validation → `Config`. |
| `huddidor/layout.py` | Pure geometry: frame rect in client, bar/inner rects, warning position. |
| `huddidor/compose.py` | `HudLayers` (load + resize cache) and `compose_hud()` / `render_warning()` with Pillow. |
| `huddidor/layered.py` | `LayeredWindow`: click-through per-pixel-alpha popup (generalised korribrr `AlertWindow`). |
| `huddidor/overlay.py` | Overlay thread: message pump, tick, trail, warning timing, focus/minimize checks. |
| `tools/prepare_assets.py` | One-off: crop/rename supplied PNGs, build `health_frame_fg.png`, write preview composites. |
| `tools/probe_maxhp.py` | Live read-only probe: prints hp, formula inputs, computed max HP. |
| `assets/` | `health_*.png`, `fonts/MetalMania-Regular.ttf`, `alert_glow.png`, `sounds/run_away_little_girl.ogg`; `assets/pngs/` keeps the supplied originals. |
| `tests/test_<module>.py` | One per pure module. |

---

### Task 1: Project scaffold and read-only game access

**Files:**
- Create: `.gitignore` (copy `C:\Code\korribrr\.gitignore`), `requirements.txt`, `NOTICE`, `CLAUDE.md`, `AGENTS.md`, `huddidor/__init__.py`, `tests/__init__.py`, `tests/run_tests.bat`
- Create: `huddidor/winproc.py`, `huddidor/memory.py`, `huddidor/il2cpp.py`, `huddidor/cache.py`, `huddidor/gamepath.py`
- Copy tests: `tests/test_memory.py`, `tests/test_cache.py`, `tests/test_gamepath.py` from korribrr, imports switched to `huddidor`
- Test: `tests/test_winproc.py`

**Interfaces:**
- Produces: `winproc.find_pid(exe_name: str) -> int | None`; `winproc.open_readonly(pid: int) -> int` (handle; raises `OSError`); `winproc.module_base(pid: int, module: str) -> tuple[int, int] | None` (base, size); `winproc.close(handle)`. `memory.Game(slots_cache, process='KORRIDOR.exe')` with the korribrr read API (`read_bytes, read_u64, read_i32, read_f32, read_u8, read_string, read_array, read_list_ptrs, find_klasses, klass, learn, fields, static, off, ptr, num`), attributes `handle, base, size, delta`, and `close()`. Raises `OSError('KORRIDOR.exe not running')` when absent. `cache.ensure() -> dict`, `il2cpp.build_index(...) -> (meta, code, index)`, `gamepath.find_game() -> str | None` unchanged from korribrr.

- [ ] **Step 1: Create venv and scaffold**

Run: `py -3.12 -m venv .venv` then `.venv\Scripts\python.exe -m pip install -r requirements.txt`
Expected: installs the four packages. `CLAUDE.md` follows korribrr's structure (what it is, run/test commands, layout table, gotchas incl. "read-only: never add a write path"); `AGENTS.md` points at it.

- [ ] **Step 2: Write failing tests `tests/test_winproc.py`**

```python
class WinprocTests(unittest.TestCase):
    def test_missing_process_returns_none(self):
        self.assertIsNone(winproc.find_pid('definitely_not_running_huddidor.exe'))

    def test_finds_current_python_process(self):
        name = os.path.basename(sys.executable)
        self.assertIsNotNone(winproc.find_pid(name))

    def test_readonly_access_mask_has_no_write_rights(self):
        PROCESS_VM_WRITE, PROCESS_VM_OPERATION, PROCESS_ALL_ACCESS = 0x20, 0x8, 0x1F0FFF
        self.assertEqual(winproc.ACCESS & (PROCESS_VM_WRITE | PROCESS_VM_OPERATION), 0)
        self.assertNotEqual(winproc.ACCESS, PROCESS_ALL_ACCESS)

    def test_module_base_of_own_process(self):
        base = winproc.module_base(os.getpid(), 'kernel32.dll')
        self.assertTrue(base and base[0] > 0 and base[1] > 0)

class NoWritePathTests(unittest.TestCase):
    def test_package_never_writes_process_memory(self):
        for path in glob.glob(os.path.join(ROOT, 'huddidor', '*.py')):
            text = open(path, encoding='utf-8').read()
            for banned in ('WriteProcessMemory', 'pymem', 'write_float', 'VirtualProtectEx'):
                self.assertNotIn(banned, text, path)
```

- [ ] **Step 3: Run to verify failure** — Run: `.venv\Scripts\python.exe -m unittest tests.test_winproc -v` · Expected: `ModuleNotFoundError: huddidor.winproc`.

- [ ] **Step 4: Implement `winproc.py`** with `ACCESS = PROCESS_VM_READ (0x10) | PROCESS_QUERY_LIMITED_INFORMATION (0x1000)`, `CreateToolhelp32Snapshot` (`TH32CS_SNAPPROCESS=0x2`, `TH32CS_SNAPMODULE|TH32CS_SNAPMODULE32=0x18`) + `Process32FirstW/NextW`, `Module32FirstW/NextW`; case-insensitive names. Port `memory.py`: replace `pymem.Pymem`/`module_from_name` with `find_pid`/`open_readonly`/`module_base`, store `self.handle`, use it in `_RPM`, add `close()`; update its docstring ("read-only: opened without write rights"). Copy `il2cpp.py`, `cache.py` (its `CACHE_DIR` resolves to Huddidor's own `cache/`), `gamepath.py` (`_from_process` uses `winproc.find_pid`). Port the three korribrr tests; adjust `test_memory.py` fakes from `pm.process_handle` to `handle`.

- [ ] **Step 5: Run full suite** — Run: `.venv\Scripts\python.exe -m unittest discover -s tests -t . -v` · Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add .gitignore requirements.txt NOTICE CLAUDE.md AGENTS.md huddidor tests docs
git commit -m "feat: scaffold Huddidor with read-only game memory access"
```

---

### Task 2: Live state with marks and teeth

**Files:**
- Create: `huddidor/live.py` (port of `korribrr/live.py`)
- Test: `tests/test_live.py` (port korribrr's, with its `FakeGame`)

**Interfaces:**
- Consumes: `memory.Game` (Task 1).
- Produces: `live.GAME_STATES` (korribrr's map), `Live(slots_cache)` with `.game`, `.attach()`, `.read() -> dict` with keys `in_level: bool, started: bool, state: str|int|None, hp: float|None, stage: int|None, marks: int|None, teeth: int|None, boss: bool`. `hp` is `None` (not `0.0`) when the save isn't readable, so "unavailable" is distinguishable from "dead".

- [ ] **Step 1: Write failing tests** — keep korribrr's `test_live.py` cases (adapted: unreadable save → `hp is None`), add:

```python
def test_reads_marks_and_teeth(self):
    state = self.live_with(nums={(SAVE, 'SaveFile', 'teeth'): 3,
                                 (GS, 'GameSave', 'marks'): 12}).read()
    self.assertEqual((state['marks'], state['teeth']), (12, 3))

def test_no_save_gives_unavailable_hp(self):
    self.assertIsNone(self.live_with().read()['hp'])
```

- [ ] **Step 2: Run to verify failure** — `.venv\Scripts\python.exe -m unittest tests.test_live -v` · Expected: FAIL / import error.
- [ ] **Step 3: Implement** — `teeth` from `SaveFile.teeth` (int), `marks` from `GameSave.marks` (int), same `learn()` discipline as korribrr; drop `segment`.
- [ ] **Step 4: Run to verify pass** — same command · Expected: PASS.
- [ ] **Step 5: Commit** — `git commit -m "feat: live run state with marks and teeth"`

---

### Task 3: Max HP formula and reader

**Files:**
- Create: `huddidor/maxhp.py`, `tools/probe_maxhp.py`
- Test: `tests/test_maxhp.py`

**Interfaces:**
- Consumes: `memory.Game`, `il2cpp.build_index`, Live dict keys `stage, marks, teeth`.
- Produces:
  - `BONUS_MAX_HP_PER_LEVEL = 15`, `BONUS_HEALTH_MULTIPLIER = 39`, `BONUS_HP_PER_MARK = 60`
  - `compute_max_hp(base_hp: float, base_hp_per_mark: float, stage: int, marks: int, teeth: int, max_hp_per_level: float, hp_per_mark: float, health_multiplier: float) -> float`
  - `settings_pointer(game, code_index, disassembler) -> int | None` (port of `korribrr/player.py`'s parser, returning only the pointer; read-only)
  - `class MaxHPReader(game, code_index=None)` with `.read(state: dict) -> float | None` and `.error: str | None`. Resolves the settings pointer once (retry at most every 2 s while `None`), reads `PlayerSettings.baseHP` / `baseHPPerMark` via `game.off('PlayerSettings', name)`, reads the three bonus floats from `Player.bonusTypeAmounts` (`List<float>`: `_items +0x10`, `_size +0x18`, data `+0x20`, index bound-checked against `_size`). Returns `None` on any missing piece; sanity-rejects results outside `1 <= v <= 1e6` or non-finite.

- [ ] **Step 1: Write failing tests**

```python
def test_stock_start_is_600(self):
    self.assertEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, 0), 600)

def test_marks_teeth_and_stage_bonus(self):
    # 600 + 20*(2+1) + 10*5 + 10*3 = 740
    self.assertEqual(compute_max_hp(600, 10, 2, 5, 3, 20, 0, 0), 740)

def test_hp_per_mark_floor_is_one(self):
    self.assertEqual(compute_max_hp(600, 10, 0, 4, 0, 0, -50, 0), 604)

def test_health_multiplier(self):
    self.assertAlmostEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, 50), 900)

def test_multiplier_floor(self):
    self.assertAlmostEqual(compute_max_hp(600, 10, 0, 0, 0, 0, 0, -200), 600 * 1e-5)

def test_reader_reads_fake_memory(self):   # FakeGame exposes PlayerSettings floats + bonus List<float>
    self.assertEqual(reader_with(base_hp=600, per_mark=10, bonuses={15: 20}).read(
        dict(stage=2, marks=5, teeth=3)), 740)

def test_reader_returns_none_when_settings_missing(self): ...
def test_reader_returns_none_when_bonus_index_beyond_size(self): ...
def test_reader_rejects_insane_values(self): ...   # baseHP = 1e30 -> None
```

- [ ] **Step 2: Run to verify failure** — `.venv\Scripts\python.exe -m unittest tests.test_maxhp -v` · Expected: import error.
- [ ] **Step 3: Implement** per the Interfaces block (formula exactly as in Key decision 1). `MaxHPReader` takes an injectable `pointer_finder` (defaults to `settings_pointer` with capstone) so tests don't need disassembly.
- [ ] **Step 4: Run to verify pass** — Expected: PASS.
- [ ] **Step 5: Write `tools/probe_maxhp.py`** — attaches, prints once a second `hp, stage, marks, teeth, T15, T39, T60, baseHP, baseHPPerMark, max_hp`. Read-only. **Manual (user, game running):** at a fresh run start `max_hp` must equal the in-game max (600 stock), and after picking up a mark / an HP item it must still match the globe's max at full health.
- [ ] **Step 6: Commit** — `git commit -m "feat: compute player max HP from game formula"`

---

### Task 4: Health math and formatting

**Files:**
- Create: `huddidor/health.py`
- Test: `tests/test_health.py`

**Interfaces:**
- Produces:
  - `NORMAL, DANGER, CRITICAL = 'normal', 'danger', 'critical'`; `DANGER_AT = 0.5`, `CRITICAL_AT = 0.2`
  - `valid_hp(value) -> bool` — finite number, `0 <= value <= 1e6`
  - `display_max(hp: float, max_hp: float | None) -> float | None` — `max(max_hp, hp)`; `None` if either invalid or result `<= 0`
  - `health_fraction(hp, max_hp) -> float | None` — `clamp(hp / max_hp, 0, 1)`, `None` when unavailable
  - `health_state(fraction: float) -> str` — `>= 0.5` normal, `>= 0.2` danger, else critical
  - `format_health(hp, max_hp, show_hp=True, show_percentage=True) -> str` — e.g. `'630 / 900 (70%)'`, `'630 / 900'`, `'70%'`, `''`
  - `VISIBLE_STATES = ('play', 'boss', 'pause', 'choosePermanentRune', 'cinematic')`, `COMBAT_STATES = ('play', 'boss')`
  - `hud_visible(state: dict) -> bool` — `in_level and started and state in VISIBLE_STATES and valid_hp(hp) and hp > 0`
  - `in_combat(state: dict) -> bool` — `hud_visible(state) and state['state'] in COMBAT_STATES`

- [ ] **Step 1: Write failing tests**

```python
def test_fraction_partial_full_zero(self):
    self.assertAlmostEqual(health_fraction(630, 900), 0.7)
    self.assertEqual(health_fraction(900, 900), 1.0)
    self.assertEqual(health_fraction(0, 900), 0.0)

def test_fraction_unavailable(self):
    for hp, mx in [(None, 900), (float('nan'), 900), (500, None), (500, 0), (-5, 900), (1e30, 900)]:
        self.assertIsNone(health_fraction(hp, mx), (hp, mx))

def test_display_max_never_below_hp(self):
    self.assertEqual(display_max(950, 900), 950)
    self.assertEqual(health_fraction(950, 900), 1.0)
    self.assertEqual(format_health(950, 900), '950 / 950 (100%)')

def test_state_boundaries(self):
    self.assertEqual(health_state(0.5), NORMAL)
    self.assertEqual(health_state(0.4999), DANGER)
    self.assertEqual(health_state(0.2), DANGER)
    self.assertEqual(health_state(0.1999), CRITICAL)
    self.assertEqual(health_state(0.0), CRITICAL)

def test_format_rounding(self):
    self.assertEqual(format_health(630, 900), '630 / 900 (70%)')
    self.assertEqual(format_health(0.4, 900), '1 / 900 (0%)')        # ceil hp, floor percent
    self.assertEqual(format_health(449.9, 900), '450 / 900 (49%)')
    self.assertEqual(format_health(630, 900, show_percentage=False), '630 / 900')
    self.assertEqual(format_health(630, 900, show_hp=False), '70%')
    self.assertEqual(format_health(630, 900, False, False), '')

def test_visibility_and_combat(self):
    base = dict(in_level=True, started=True, hp=500.0)
    self.assertTrue(hud_visible(dict(base, state='pause')))
    self.assertTrue(hud_visible(dict(base, state='choosePermanentRune')))
    self.assertFalse(in_combat(dict(base, state='pause')))
    self.assertTrue(in_combat(dict(base, state='boss')))
    for hidden in [dict(base, state='defeat'), dict(base, state='win'), dict(base, in_level=False, state='play'),
                   dict(base, state='play', hp=0.0), dict(base, state='play', hp=None), dict(base, state=99)]:
        self.assertFalse(hud_visible(hidden), hidden)
```

- [ ] **Step 2: Run to verify failure** · **Step 3: Implement** · **Step 4: Run to verify pass** (`tests.test_health`)
- [ ] **Step 5: Commit** — `git commit -m "feat: health fraction, states and text formatting"`

---

### Task 5: Damage trail

**Files:**
- Create: `huddidor/trail.py`
- Test: `tests/test_trail.py`

**Interfaces:**
- Produces: `class DamageTrail(hold: float = 0.25, drain: float = 0.6)` with
  - `reset(fraction: float | None = None) -> None` — trail = fraction (or unset), no animation
  - `update(fraction: float, now: float, running: bool = True, max_changed: bool = False) -> float` — returns the trail fraction to draw (always `>= fraction`)
  - `value: float | None` property

Behaviour (spec §7): first update initialises trail = fraction. On a drop (`fraction < shown`): keep the currently *displayed* trail value as the new start, restart hold at `now`. During hold the trail stays at start; then it eases linearly from start to the *current* fraction over `drain` seconds; done → equals fraction. Healing (`fraction >= shown`) snaps trail to fraction. `max_changed=True` snaps trail to fraction (no fake damage). `running=False` freezes the displayed value and shifts the animation clock by the frozen time, so the animation resumes where it stopped. `hold=0, drain=0` (or trail disabled) → always returns fraction.

- [ ] **Step 1: Write failing tests**

```python
def setUp(self): self.t = DamageTrail(0.25, 0.6)

def test_initialises_to_current(self):
    self.assertEqual(self.t.update(0.8, 0.0), 0.8)

def test_holds_then_drains_to_current(self):
    self.t.update(1.0, 0.0)
    self.assertEqual(self.t.update(0.7, 1.0), 1.0)
    self.assertEqual(self.t.update(0.7, 1.2), 1.0)                  # still holding
    self.assertAlmostEqual(self.t.update(0.7, 1.25 + 0.3), 0.85)    # halfway through drain
    self.assertEqual(self.t.update(0.7, 1.25 + 0.6), 0.7)

def test_new_damage_restarts_hold_from_displayed_value(self):
    self.t.update(1.0, 0.0); self.t.update(0.7, 1.0)
    shown = self.t.update(0.7, 1.55)                                 # 0.85
    self.assertAlmostEqual(self.t.update(0.5, 1.55), shown)
    self.assertAlmostEqual(self.t.update(0.5, 1.75), shown)          # hold restarted
    self.assertEqual(self.t.update(0.5, 1.55 + 0.25 + 0.6), 0.5)

def test_healing_never_leaves_trail_below_fill(self):
    self.t.update(1.0, 0.0); self.t.update(0.5, 1.0)
    self.assertEqual(self.t.update(0.9, 1.1), 1.0)                   # still above fill: keep
    self.assertGreaterEqual(self.t.update(0.95, 1.6), 0.95)          # draining toward the healed fill, never below it
    self.assertEqual(self.t.update(0.95, 1.25 + 0.6), 0.95)

def test_heal_above_trail_snaps(self):
    self.t.update(0.5, 0.0)
    self.assertEqual(self.t.update(0.8, 0.1), 0.8)

def test_max_change_syncs_without_trail(self):
    self.t.update(1.0, 0.0)
    self.assertEqual(self.t.update(0.8, 0.1, max_changed=True), 0.8)

def test_paused_freezes_and_resumes(self):
    self.t.update(1.0, 0.0); self.t.update(0.7, 1.0)
    frozen = self.t.update(0.7, 1.55, running=False)
    self.assertEqual(self.t.update(0.7, 5.0, running=False), frozen)
    self.assertAlmostEqual(self.t.update(0.7, 5.0), frozen)
    self.assertEqual(self.t.update(0.7, 5.0 + 0.3), 0.7)

def test_reset(self):
    self.t.update(1.0, 0.0); self.t.update(0.3, 1.0)
    self.t.reset(1.0)
    self.assertEqual(self.t.update(1.0, 1.1), 1.0)

def test_zero_durations_track_immediately(self):
    t = DamageTrail(0, 0); t.update(1.0, 0); self.assertEqual(t.update(0.4, 0.01), 0.4)
```

- [ ] **Step 2: Run to verify failure** · **Step 3: Implement** · **Step 4: Run to verify pass** (`tests.test_trail`)
- [ ] **Step 5: Commit** — `git commit -m "feat: damage trail animation"`

---

### Task 6: Low-health alert and HUD controller

**Files:**
- Create: `huddidor/alert.py` (port of `korribrr/alert.py`), `huddidor/controller.py`
- Test: `tests/test_alert.py` (port korribrr's sound/alpha/validation tests), `tests/test_controller.py`

**Interfaces:**
- Consumes: `health.*` (Task 4).
- Produces:
  - `alert.DEFAULTS = dict(enabled=True, threshold=0.5, recovery_threshold=0.6, duration=2.0, sound=True)`, `alert.validate_settings(threshold, recovery, duration) -> (t, r, d, warning|None)` (verbatim port), `alert.alert_alpha(elapsed, duration) -> float` (verbatim port, same pulse/fade constants), `alert.play_sound(path=SOUND_PATH) -> bool` (verbatim port; `SOUND_PATH = assets/sounds/run_away_little_girl.ogg`).
  - `alert.LowHealthAlert(threshold=0.5, recovery=0.6)` simplified to fractions: `.armed`, `.reset()`, `.update(fraction: float, combat: bool) -> bool` (fires once when armed and `fraction < threshold` in combat; rearms when `fraction >= recovery`, also outside combat so pause-healing rearms; never fires outside combat).
  - `controller.HudState` frozen dataclass: `visible: bool = False, combat: bool = False, hp: float = 0.0, max_hp: float = 0.0, run_id: int = 0`; `controller.HIDDEN = HudState()`.
  - `controller.HudController(alert: LowHealthAlert | None)` with `.update(state: dict | None, max_hp: float | None) -> tuple[HudState, bool]` (bool = fire warning now) and `.disconnect() -> HudState`. Tracks the run: a new run starts when `started` goes False→True, or `stage` decreases; on new run: `run_id += 1`, alert reset, peak reset. `max_hp=None` falls back to the peak valid HP this run. `state=None` = memory unavailable → `HIDDEN`. Never fires when not `in_combat`. Also `.clear_warning: bool` property: True when the run ended, player died, or HUD hidden for a non-pause reason (overlay uses it to cancel a visible warning).

- [ ] **Step 1: Port korribrr alert tests** (`alert_alpha`, `validate_settings`, `play_sound` mocks), rewrite detector tests on fractions:

```python
def run(det, fractions, combat=True): return [det.update(f, combat) for f in fractions]

def test_fires_below_threshold_once(self):
    self.assertEqual(run(self.d, [1.0, 0.6, 0.49, 0.4, 0.1]), [False, False, True, False, False])
def test_exactly_at_threshold_does_not_fire(self): self.assertEqual(run(self.d, [1.0, 0.5]), [False, False])
def test_fluctuating_around_threshold_fires_once(self):
    self.assertEqual(run(self.d, [1, .49, .51, .49, .55, .48, .58, .47]).count(True), 1)
def test_rearms_at_recovery(self):
    self.assertEqual(run(self.d, [1, .49, .59, .45, .6, .45]), [False, True, False, False, False, True])
def test_never_fires_outside_combat(self): self.assertEqual(run(self.d, [1, .1], combat=False), [False, False])
def test_pause_preserves_disarmed_state(self):
    run(self.d, [1, .4]); self.d.update(.4, False); self.assertFalse(self.d.update(.3, True))
```

- [ ] **Step 2: Write `tests/test_controller.py`**

```python
def s(hp, state='play', started=True, in_level=True, stage=0): return dict(hp=hp, state=state, started=started, in_level=in_level, stage=stage)

def test_visible_state_carries_hp_and_max(self):
    hud, fire = self.c.update(s(630.0), 900.0)
    self.assertEqual((hud.visible, hud.combat, hud.hp, hud.max_hp, fire), (True, True, 630.0, 900.0, False))
def test_fires_once_and_not_in_menu(self):
    self.c.update(s(900.0), 900.0)
    self.assertTrue(self.c.update(s(400.0), 900.0)[1])
    self.assertFalse(self.c.update(s(300.0), 900.0)[1])
    c = HudController(LowHealthAlert()); self.assertFalse(c.update(s(100.0, in_level=False), 900.0)[1])
def test_pause_keeps_hud_visible_without_combat(self):
    hud, _ = self.c.update(s(500.0, state='pause'), 900.0); self.assertTrue(hud.visible); self.assertFalse(hud.combat)
def test_defeat_hides_and_clears(self):
    hud, _ = self.c.update(s(0.0, state='defeat'), 900.0); self.assertFalse(hud.visible); self.assertTrue(self.c.clear_warning)
def test_new_run_resets_alert_and_bumps_run_id(self):
    self.c.update(s(900.0), 900.0); self.c.update(s(400.0), 900.0)
    first = self.c.update(s(400.0), 900.0)[0].run_id
    self.c.update(s(0.0, started=False, in_level=False), None)
    hud, _ = self.c.update(s(600.0), 600.0)
    self.assertEqual(hud.run_id, first + 1)
    self.assertTrue(self.c.update(s(250.0), 600.0)[1])          # alert re-armed
def test_stage_decrease_is_new_run(self): ...
def test_invalid_hp_hides_and_does_not_fire(self):
    for bad in (None, float('nan'), -1.0, 1e30):
        hud, fire = self.c.update(s(bad), 900.0); self.assertEqual((hud.visible, fire), (False, False))
def test_missing_max_falls_back_to_peak(self):
    self.c.update(s(800.0), None); hud, _ = self.c.update(s(400.0), None); self.assertEqual(hud.max_hp, 800.0)
def test_disconnect_hides_and_resets(self):
    self.c.update(s(900.0), 900.0); self.c.update(s(400.0), 900.0)
    self.assertEqual(self.c.disconnect(), HIDDEN)
    self.c.update(s(900.0), 900.0)
    self.assertTrue(self.c.update(s(400.0), 900.0)[1])          # armed again after reconnect
```

- [ ] **Step 3: Run to verify failure** — `.venv\Scripts\python.exe -m unittest tests.test_alert tests.test_controller -v`
- [ ] **Step 4: Implement** both modules per Interfaces. `HudController` uses `health.display_max`, `health_fraction`, `hud_visible`, `in_combat`; `alert=None` means alerts disabled.
- [ ] **Step 5: Run to verify pass** · **Step 6: Commit** — `git commit -m "feat: low-health alert and HUD controller"`

---

### Task 7: Configuration and layout geometry

**Files:**
- Create: `huddidor/config.py`, `huddidor/layout.py`, `huddidor.ini`
- Test: `tests/test_config.py`, `tests/test_layout.py`

**Interfaces:**
- Produces:
  - `config.Config` frozen dataclass: `hud_enabled=True, scale=1.0, x=0.5, y=0.12, show_hp=True, show_percentage=True, show_threshold_markers=True, trail_enabled=True, hold=0.25, drain=0.6, alert_enabled=True, threshold=0.5, recovery=0.6, duration=2.0, sound=True`.
  - `config.load_config(path: str) -> tuple[Config, list[str]]` — missing file/section/key → default; unparsable or out-of-range → default + one warning line naming `section.key`. Ranges: `scale` 0.25–4.0, `x`,`y` 0.0–1.0, `hold`,`drain` 0–5 s, alert values via `alert.validate_settings`.
  - `layout.FRAME_ASPECT` (cropped frame h/w; set by Task 8, initial `695/2123`), `layout.WIDTH_FRACTION = 0.20`, `layout.MIN_FRAME_W = 120`.
  - `layout.BAR_BOUNDS = (0.088, 0.541, 0.910, 0.806)` — trough rect in frame-normalized coords (x0, y0, x1, y1); `layout.FILL_INSET = (0.019, 0.153, 0.981, 0.870)` — fill/trail rect inside the trough rect. Both tuned in Task 8.
  - `layout.frame_rect(client: tuple[int,int,int,int], scale, x, y) -> tuple[int,int,int,int] | None` — screen `(left, top, w, h)`; `w = round(client_w * 0.20 * scale)` floored at `MIN_FRAME_W`, capped at `client_w`; `h = round(w * FRAME_ASPECT)`; horizontally centred on `client_x + client_w*x`, top at `client_y + client_h*y`; then clamped fully inside the client. `None` if the client is smaller than the frame minimum or has zero size.
  - `layout.sub_rect(w: int, h: int, bounds) -> tuple[int,int,int,int]` — integer `(x0, y0, x1, y1)` in local pixels.
  - `layout.warning_position(frame: tuple, warn_w: int, warn_h: int, client: tuple, margin_y: int) -> tuple[int,int]` — warning centred on the frame's centre-x; its text bottom sits `0.05*frame_h` above the frame top; top clamped to `client_y`.

- [ ] **Step 1: Write failing tests**

```python
# test_config.py
def test_missing_file_gives_defaults(self): self.assertEqual(load_config('nope.ini'), (Config(), []))
def test_spec_example_parses(self): ...                   # write spec §9 INI to a temp file; equals Config()
def test_partial_file_fills_defaults(self): ...           # only [hud] scale = 1.5 -> scale 1.5, rest default
def test_invalid_values_fall_back_with_warnings(self):
    cfg, warnings = load(dict(hud=dict(scale='huge', x='1.7'), damage_trail=dict(hold_duration='-1')))
    self.assertEqual((cfg.scale, cfg.x, cfg.hold), (1.0, 0.5, 0.25)); self.assertEqual(len(warnings), 3)
def test_bad_alert_thresholds_use_alert_defaults(self):
    cfg, w = load(dict(low_health_alert=dict(threshold='0.7', recovery_threshold='0.6')))
    self.assertEqual((cfg.threshold, cfg.recovery), (0.5, 0.6)); self.assertTrue(w)
def test_booleans(self): ...                              # 'false','no','0','off' -> False

# test_layout.py
def test_default_frame_1080p(self):
    left, top, w, h = frame_rect((0, 0, 1920, 1080), 1.0, 0.5, 0.12)
    self.assertEqual((w, top), (384, 130)); self.assertEqual(left, (1920 - 384) // 2)
def test_follows_window_origin(self):
    self.assertEqual(frame_rect((100, 50, 1920, 1080), 1, .5, .12)[:2], (100 + 768, 50 + 130))
def test_scale_preserves_aspect(self):
    _, _, w, h = frame_rect((0, 0, 1920, 1080), 1.5, .5, .12); self.assertAlmostEqual(h / w, FRAME_ASPECT, places=2)
def test_layout_clamped_inside_client(self):
    l, t, w, h = frame_rect((0, 0, 1920, 1080), 4.0, 1.0, 1.0)
    self.assertTrue(l >= 0 and t >= 0 and l + w <= 1920 and t + h <= 1080)
def test_layout_tiny_client(self):
    self.assertIsNone(frame_rect((0, 0, 0, 0), 1, .5, .12)); self.assertIsNone(frame_rect((0, 0, 100, 30), 1, .5, .12))
    self.assertIsNotNone(frame_rect((0, 0, 320, 200), 1, .5, .12))
def test_warning_sits_above_frame_and_clamps(self):
    x, y = warning_position((768, 130, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)
    self.assertEqual(x, 768 + 192 - 150); self.assertTrue(y + 120 - 30 <= 130)
    self.assertEqual(warning_position((768, 0, 384, 125), 300, 120, (0, 0, 1920, 1080), 30)[1], 0)
```

- [ ] **Step 2: Run to verify failure** · **Step 3: Implement**; write `huddidor.ini` = spec §9 with a one-line comment per key. · **Step 4: Run to verify pass**
- [ ] **Step 5: Commit** — `git commit -m "feat: config loading and HUD layout geometry"`

---

### Task 8: Asset preparation and HUD composition

**Files:**
- Create: `tools/prepare_assets.py`, `huddidor/compose.py`
- Create (generated, committed): `assets/health_frame.png`, `assets/health_frame_fg.png`, `assets/health_empty.png`, `assets/health_fill.png`, `assets/health_damage.png`
- Copy from korribrr: `assets/fonts/MetalMania-Regular.ttf` (+ `README.txt` licence note), `assets/pngs/glow.png` → `assets/alert_glow.png`, `assets/wavs/run_away_little_girl.ogg` → `assets/sounds/run_away_little_girl.ogg`
- Modify: `huddidor/layout.py` (final `FRAME_ASPECT`, `BAR_BOUNDS`, `FILL_INSET`)
- Test: `tests/test_compose.py`

**Interfaces:**
- Consumes: `layout.*` (Task 7), `health.health_state/format_health` (Task 4), `config.Config`.
- Produces:
  - `compose.HudLayers(asset_dir: str = ASSET_DIR, font_path: str = FONT_PATH)` — loads the five PNGs once as RGBA (`.ok: bool`, `.error`). `.sized(w: int, h: int) -> SizedLayers` returns cached resized layers keyed on `(w, h)` (keeps the last 4): frame, frame_fg, trough (at `BAR_BOUNDS`), full-width fill and trail (at `FILL_INSET` within the trough, resized once — **never** per fraction), amber and red halos, marker strip, font. All resizes `Image.LANCZOS`.
  - `compose.compose_hud(sized: SizedLayers, fraction: float, trail: float, text: str, state: str, markers: bool) -> PIL.Image.Image` — RGBA of the frame size. Order: frame → halo (danger/critical only) → trough → trail crop `[0, round(inner_w*trail))` → fill crop `[0, round(inner_w*fraction))` → frame_fg → markers at 50% and 20% of inner width → text centred in the inner rect.
  - `compose.render_warning(client_h: int, font_path, glow_path) -> tuple[w, h, margin_y, PIL.Image]` — port of korribrr `AlertWindow._render` with `MOVE!` only (no "LOW HEALTH" line), size `0.065 * client_h`, `PRIMARY_COLOR (255, 64, 40)`, outline `(20, 4, 4)`, glow `#D01414` at 0.75.
  - `compose.to_bgra_premultiplied(image) -> bytes` (from korribrr: `convert('RGBa')`, swap to BGRA).
  - Look constants: halo `DANGER_GLOW = ('#FFB040', 0.55)`, `CRITICAL_GLOW = ('#FF2A1A', 0.85)`, Gaussian blur radius `0.12 * inner_h`; marker 2 px (scaled, min 1) `(20, 8, 4, 200)` with 1 px `(232, 220, 200, 140)` highlight, inset 15% top/bottom; text `Metal Mania`, size `0.62 * inner_h`, fill `(245, 236, 220)`, stroke `max(1, size // 9)` `(15, 5, 3)`.

- [ ] **Step 1: Write `tools/prepare_assets.py`** — reads `assets/pngs/{bar,empty,health,glow}.png`, crops with these starting boxes (measured from alpha bounds; `glow` trimmed to its core so the noisy red fringe is dropped):

```python
CROP = {'health_frame':  ('bar.png',    (28, 12, 2151, 707)),
        'health_empty':  ('empty.png',  (113, 252, 2058, 468)),
        'health_fill':   ('health.png', (54, 289, 2118, 435)),
        'health_damage': ('glow.png',   (100, 297, 2062, 437))}
# Frame ornaments that overlap the trough, in cropped-frame pixels (skull banners + jaw, side banners, bottom crest).
FG_REGIONS = [(840, 270, 1290, 470), (65, 390, 190, 640), (1935, 390, 2055, 640), (830, 520, 1300, 695)]
FG_MIN_LUMA = 60       # inside a region keep only bright/red ornament pixels, not the dark trough
```

`health_frame_fg.png` = frame pixels inside `FG_REGIONS` with `max(r, g, b) >= FG_MIN_LUMA`, alpha preserved, transparent elsewhere. `--preview DIR` writes composites at 100/70/45/15/0 % (using `compose_hud`) at 384 px and 768 px wide.

- [ ] **Step 2: Run the tool and tune** — `.venv\Scripts\python.exe tools\prepare_assets.py --preview C:\Users\<you>\AppData\Local\Temp\huddidor_preview`, open the previews (Read tool), adjust `CROP`, `FG_REGIONS`, `FG_MIN_LUMA`, `BAR_BOUNDS`, `FILL_INSET` until: fill sits inside the trough with no gap at 100% and no spill past the rounded ends; banners, skull jaw, bones and side banners are drawn **over** the fill; no red crack lines from the frame's own trough appear over the fill; transparent corners stay transparent. Set `FRAME_ASPECT = cropped_h / cropped_w`. Save final previews to `docs/previews/` for the reviewer.

- [ ] **Step 3: Write failing tests `tests/test_compose.py`** (real assets, Pillow only, no windows):

```python
def setUp(self): self.sized = HudLayers().sized(384, round(384 * FRAME_ASPECT))

def test_output_matches_frame_size_and_keeps_transparency(self):
    img = compose_hud(self.sized, 1.0, 1.0, '', NORMAL, False)
    self.assertEqual(img.size, (384, round(384 * FRAME_ASPECT))); self.assertEqual(img.getpixel((0, 0))[3], 0)

def test_fill_is_clipped_not_stretched(self):
    full = compose_hud(self.sized, 1.0, 1.0, '', NORMAL, False)
    half = compose_hud(self.sized, 0.5, 0.5, '', NORMAL, False)
    x0, y0, x1, y1 = self.sized.inner; probe = (x0 + (x1 - x0) // 4, (y0 + y1) // 2)
    self.assertEqual(full.getpixel(probe), half.getpixel(probe))     # same texel left of the cut

def test_zero_health_shows_empty_trough(self):
    zero = compose_hud(self.sized, 0.0, 0.0, '', CRITICAL, False)
    empty = compose_hud(self.sized, 0.0, 0.0, '', NORMAL, False)
    x0, y0, x1, y1 = self.sized.inner
    self.assertEqual(zero.crop((x0 + 5, y0 + 5, x1 - 5, y1 - 5)).tobytes(), empty.crop((x0 + 5, y0 + 5, x1 - 5, y1 - 5)).tobytes())

def test_trail_visible_between_fill_and_trail(self):
    a = compose_hud(self.sized, 0.5, 0.5, '', NORMAL, False); b = compose_hud(self.sized, 0.5, 0.9, '', NORMAL, False)
    x0, y0, x1, y1 = self.sized.inner; p = (x0 + int((x1 - x0) * 0.7), (y0 + y1) // 2)
    self.assertNotEqual(a.getpixel(p), b.getpixel(p))

def test_nothing_drawn_outside_frame_alpha(self): ...   # pixels transparent in health_frame stay transparent at 100% + critical
def test_states_differ_only_by_halo(self): ...          # NORMAL vs DANGER vs CRITICAL images differ; fill texels identical
def test_resized_layers_are_cached(self):
    layers = HudLayers(); self.assertIs(layers.sized(384, 125), layers.sized(384, 125))
def test_missing_assets_reports_not_ok(self):
    self.assertFalse(HudLayers(asset_dir=tempfile.mkdtemp()).ok)
def test_render_warning_has_soft_alpha(self):
    w, h, margin, img = render_warning(1080, FONT_PATH, GLOW_PATH); alphas = set(img.getchannel('A').getdata())
    self.assertTrue(len(alphas) > 10 and 0 in alphas and 255 in alphas)
```

- [ ] **Step 4: Run to verify failure** · **Step 5: Implement `compose.py`** · **Step 6: Run to verify pass** (`tests.test_compose`) and full suite.
- [ ] **Step 7: Commit** — `git add assets tools huddidor tests docs/previews && git commit -m "feat: prepared HUD assets and Pillow composition"`

---

### Task 9: Layered windows and overlay thread

**Files:**
- Create: `huddidor/layered.py`, `huddidor/overlay.py`
- Test: `tests/test_overlay.py`

**Interfaces:**
- Consumes: `controller.HudState/HIDDEN`, `trail.DamageTrail`, `alert.alert_alpha`, `compose.*`, `layout.*`, `health.*`, `config.Config`.
- Produces:
  - `layered.LayeredWindow()` — `.create() -> bool`, `.update(image_bgra: bytes, size: (w, h), pos: (x, y), alpha: float = 1.0) -> bool` (re-uploads the DIB only when the bytes object changes; otherwise just moves/re-blends), `.move(pos)`, `.hide()`, `.destroy()`, `.failed`. Window: `WS_POPUP`, ex-style `WS_EX_TOPMOST|WS_EX_TRANSPARENT|WS_EX_TOOLWINDOW|WS_EX_LAYERED|WS_EX_NOACTIVATE`, shown with `SWP_NOACTIVATE`. Code moved from korribrr `alert_window.py` (`_bind`, `_upload`, `UpdateLayeredWindow` call, `_pump`).
  - `overlay.game_rect(title='KORRIDOR') -> (x, y, w, h) | None` and `overlay.game_is_foreground()` (verbatim from korribrr `overlay.py`).
  - `overlay.Overlay(config: Config, require_game=True, require_focus=True)` — `.start()`, `.publish(state: HudState)`, `.alert()` (start/restart the warning), `.clear_alert()`, `.stop()` (joins ≤5 s; destroys both windows on the overlay thread).
  - `overlay.OverlayModel(config)` — the per-tick decision logic, no Win32: `.tick(state: HudState, rect, focused: bool, now: float, commands: list) -> Frame` where `Frame` = `(hud_visible: bool, frame_rect, fraction, trail, text, health_state, warning_alpha: float)`. This is what the unit tests drive.

Tick rules (`TICK_MS = 33`): HUD shown only if `state.visible and rect and (focused or not require_focus)` and `frame_rect(...)` is not `None`; `DamageTrail.update(fraction, now, running=state.combat, max_changed=max_hp changed by > 0.5)`; `state.run_id` change → `trail.reset(fraction)`; trail disabled in config → trail = fraction. Warning: `('start',)` sets `started=now`; `('clear',)` cancels; alpha = `alert_alpha(now - started, duration)`; drawn only while `state.combat` and focused (hidden otherwise; real-time clock keeps running, as korribrr). Rendering: recompose only when `(size, fill_px, trail_px, text, health_state, markers)` changes; reposition with `move()` when only the rect origin changes; warning bitmap re-rendered only when `client_h` changes.

- [ ] **Step 1: Write failing tests for `OverlayModel`**

```python
def test_hidden_when_unfocused_or_minimized(self):
    self.assertFalse(self.m.tick(VISIBLE, RECT, False, 0.0, []).hud_visible)
    self.assertFalse(self.m.tick(VISIBLE, None, True, 0.0, []).hud_visible)
def test_hidden_state_never_shows_values(self): self.assertFalse(self.m.tick(HIDDEN, RECT, True, 0, []).hud_visible)
def test_trail_follows_damage_in_real_time(self):
    self.m.tick(hs(900), RECT, True, 0.0, []); f = self.m.tick(hs(630), RECT, True, 0.1, [])
    self.assertAlmostEqual(f.fraction, 0.7); self.assertEqual(f.trail, 1.0)
    self.assertAlmostEqual(self.m.tick(hs(630), RECT, True, 1.0, []).trail, 0.7)
def test_trail_frozen_while_paused(self): ...           # hs(630, combat=False): trail stays 1.0 across ticks
def test_new_run_resets_trail(self): ...                # run_id bump -> trail == fraction
def test_warning_alpha_and_expiry(self):
    self.m.tick(hs(400), RECT, True, 0.0, [('start',)])
    self.assertGreater(self.m.tick(hs(400), RECT, True, 1.0, []).warning_alpha, 0)
    self.assertEqual(self.m.tick(hs(400), RECT, True, 2.1, []).warning_alpha, 0)
def test_warning_hidden_outside_combat_and_cleared(self): ...
def test_trail_disabled_tracks_fill(self): ...
```

- [ ] **Step 2: Run to verify failure** · **Step 3: Implement `layered.py`, `OverlayModel`, then `Overlay`** (thread: `_set_dpi_awareness()`, create `HudLayers` + two `LayeredWindow`s, loop `pump → model.tick → render → sleep(TICK_MS)` until stop; any rendering exception prints once and disables that window, never kills the loop). Add a `python -m huddidor.overlay` self-test that shows a fake damage sequence (900 → 630 → 400 → heal 700) over the screen for 8 s with `require_game=False, require_focus=False`.
- [ ] **Step 4: Run to verify pass** (`tests.test_overlay`) and full suite.
- [ ] **Step 5: Manual self-test** — `.venv\Scripts\python.exe -m huddidor.overlay` · Expected: frame upper-center, trail holds then drains, amber then red halo, `MOVE!` pulse+fade above the frame, mouse clicks pass through, focus never leaves the terminal.
- [ ] **Step 6: Commit** — `git commit -m "feat: click-through layered overlay with damage trail and warning"`

---

### Task 10: Main loop, launcher and docs

**Files:**
- Create: `huddidor.py`, `huddidor.bat`, `README.md`
- Modify: `CLAUDE.md` (final layout table)
- Test: `tests/test_main.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `huddidor.main(argv) -> int`; `huddidor.poll_once(ctx: Context, now: float) -> None` where `Context` holds `live, maxhp_reader, controller, overlay, config, slots, connected` — split out so tests drive it with fakes.

Loop (`POLL = 0.05`, `CACHE_RETRY = 5.0`): `cache.ensure()` with retry; lazily `Live(slots)`; `state = live.read()`; build `il2cpp.build_index(extra=())` once per attach (in a background thread so the first frames aren't blocked; `MaxHPReader` returns `None` → controller uses peak fallback until ready); `max_hp = reader.read(state)`; `hud, fire = controller.update(state, max_hp)`; publish when `hud` changed; on `fire`: print `low health: %d / %d HP`, `play_sound()` if `config.sound`, `overlay.alert()`; `controller.clear_warning` → `overlay.clear_alert()` once. Any exception from reading → `print('lost connection: …')` once, `overlay.publish(controller.disconnect())`, `overlay.clear_alert()`, drop `live`/reader/index, `game.close()`, retry next poll. `config.hud_enabled = False` → print and exit 0. Ctrl+C → `overlay.stop()` in `finally`. Prints one warning line per config problem and, once, the max-HP fallback reason.

- [ ] **Step 1: Write failing tests**

```python
def test_fire_plays_sound_and_alerts_once(self): ...     # FakeLive hp 900 -> 400 -> 300: sound x1, overlay.alert x1
def test_silent_when_sound_disabled(self): ...
def test_read_error_hides_and_reconnects(self):
    ctx = make_ctx(FakeLive([900.0, OSError('gone')])); poll_once(ctx, 0); poll_once(ctx, .05)
    self.assertEqual(ctx.overlay.published[-1], HIDDEN); self.assertIsNone(ctx.live); self.assertTrue(ctx.overlay.cleared)
def test_publishes_only_on_change(self): ...
def test_alert_disabled_never_fires(self): ...
```

- [ ] **Step 2: Run to verify failure** · **Step 3: Implement** · **Step 4: Run full suite** — Expected: all PASS.
- [ ] **Step 5: Write `README.md`** — what it is, read-only guarantee, install/run (`huddidor.bat`), every INI key, running alongside KORRIBRR (both work; set KORRIBRR's `[low_health_alert] enabled = false` to avoid two `MOVE!` warnings and two sounds), troubleshooting (windowed/borderless only — layered windows can't draw over exclusive fullscreen), attribution. Port `huddidor.bat` from `gobrr.bat` (import check `capstone, pefile, PIL, miniaudio`).
- [ ] **Step 6: Manual in-game checklist (user, game running)** — run `huddidor.bat` and verify every spec §13 manual item: alignment/transparency; fill accuracy vs the native globe; text at 1280×720, 1920×1080, 2560×1440; follows move/resize; hides when minimized/unfocused, in menu, after death; visible in pause and rune selection; boss fight; trail responsiveness; `MOVE!` + sound once at <50 %, rearm at ≥60 %; `tools\probe_maxhp.py` agrees with the globe; run together with `gobrr.bat`; no FPS drop.
- [ ] **Step 7: Commit** — `git commit -m "feat: Huddidor main loop, launcher and README"`

---

## Spec coverage map

| Spec § | Task |
|---|---|
| 1 references / independence | 1, 2, 6 (ports), Global Constraints |
| 2 assets, crop, fg layer, caching | 8 (+ `HudLayers` cache), 9 (no per-tick reloads) |
| 3 position/size/follow window | 7 (`frame_rect`), 9 (move on rect change) |
| 4 fill, order, clipping, empty at 0 | 8 |
| 5 text | 4 (`format_health`), 8 (draw) |
| 6 markers, states, glow | 4 (`health_state`), 8 (halo, markers) |
| 7 damage trail | 5, 9 |
| 8 warning + sound + rearm | 6, 8 (`render_warning`), 9, 10 |
| 9 config | 7 |
| 10 visibility, reconnect, close | 4, 6, 9, 10 |
| 11 architecture | File Structure |
| 12 constraints | 1 (read-only), 9 (click-through/no focus), Global Constraints |
| 13 tests | every task; manual list in 10 |
| 14 acceptance | Task 10 Step 6 |
