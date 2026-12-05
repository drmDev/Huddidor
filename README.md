# Huddidor

A player health HUD for KORRIDOR (Unity, IL2CPP). It draws the health frame, a fill that
matches your hit points, a damage trail, and a low-health `MOVE!` warning with a sound, as a
click-through overlay on top of the game window.

> **Fork notice.** The memory reader, IL2CPP method lookup, game-path detection and the
> class-slot cache are derived from
> [linygany1/korridor-helper](https://github.com/linygany1/korridor-helper) by **linygany1**
> (KORRIDOR Helper), via the sibling project KORRIBRR, and trimmed to what Huddidor needs. Thanks
> to linygany1 for the groundwork. The upstream repository has no license file; permission is
> being sought. See [NOTICE](NOTICE). The HUD itself is original to this project. Not affiliated
> with the game's developers or the upstream author.

## Read-only

Huddidor only **reads** game memory. The process is opened with read rights only, there is no
code path that writes to the game, and the test suite checks the sources for write APIs. It never
changes speed, health or any other game value.

## Requirements

* Windows 10 or 11 (64-bit)
* Python 3.11+
* KORRIDOR on Steam, running **windowed or borderless**

## Install and run

Double-click `huddidor.bat`. It finds Python 3, installs the requirements if they are missing
(`capstone`, `pefile`, `Pillow`, `miniaudio`) and starts Huddidor. To do it by hand:

```
pip install -r requirements.txt
python huddidor.py
```

Keep the window open. Start the game before or after; Huddidor waits for it. Ctrl+C quits. No
manual data extraction is needed: on the first run it builds `cache\klass_slots.json` from the
game files (a few seconds) and rebuilds it when `GameAssembly.dll` changes size (game update).

The HUD hides itself in menus, after death, and when the game is minimized or not focused. If
the exact max HP cannot be read it falls back to the highest HP seen this run and says so once
in the console.

## Settings

`huddidor.ini` (edit, then restart). Missing or invalid values fall back to the defaults below
and a warning is printed.

| Section | Key | Default | Meaning |
|---|---|---|---|
| `[hud]` | `enabled` | `true` | Show the HUD at all. `false` makes Huddidor exit immediately. |
| `[hud]` | `scale` | `0.8` | Size multiplier, 0.25 to 4.0. |
| `[hud]` | `position` | `bottom-center` | Preset: `bottom-center`, `bottom-left`, `bottom-right`, `top-center`, `top-left`, `top-right`. The `MOVE!` warning goes above a bottom HUD and below a top one. |
| `[hud]` | `x` | unset | Optional. Overrides the preset's horizontal centre (fraction of the window width, 0.0 to 1.0). |
| `[hud]` | `y` | unset | Optional. Overrides the preset's top edge (fraction of the window height, 0.0 to 1.0). |
| `[hud]` | `show_hp` | `true` | Show the current/max hit points text. |
| `[hud]` | `show_percentage` | `true` | Show the health percentage text. |
| `[hud]` | `show_threshold_markers` | `true` | Show the low-health threshold notches on the bar. |
| `[damage_trail]` | `enabled` | `true` | Show the trailing bar after taking damage. |
| `[damage_trail]` | `hold_duration` | `0.25` | Seconds the trail waits before draining, 0 to 5. |
| `[damage_trail]` | `drain_duration` | `0.6` | Seconds the trail takes to drain, 0 to 5. |
| `[low_health_alert]` | `enabled` | `true` | Show the low-health warning. |
| `[low_health_alert]` | `threshold` | `0.5` | Fraction of max HP below which the warning fires in combat. |
| `[low_health_alert]` | `recovery_threshold` | `0.6` | Fraction at which the warning rearms (up to 1.0). |
| `[low_health_alert]` | `duration` | `2.0` | Seconds the warning stays on screen (greater than 0). |
| `[low_health_alert]` | `sound` | `true` | Play the warning sound. |

## Running alongside KORRIBRR

Both tools work at the same time. KORRIBRR has its own low-health alert, so you would get two
`MOVE!` warnings and two sounds. Turn KORRIBRR's off in its `gobrr.ini`:

```
[low_health_alert]
enabled = false
```

## Troubleshooting

* **Nothing appears.** The game must be windowed or borderless. Layered windows cannot draw over
  exclusive fullscreen.
* **Waiting for KORRIDOR forever.** Check that the game is running. The console prints
  `game data not ready: ...` if the game files cannot be found.
* **HUD hides in the middle of play.** It only shows while the game window is focused and a run is
  active. A transient hide during scene loads is normal.
* **Max HP looks wrong.** `python tools\probe_maxhp.py` compares the computed max HP with the
  game; the console prints the fallback reason when it cannot be read.
* **Settings ignored.** Warnings about `huddidor.ini` are printed at startup, one per line.

## Known limitations

* **Max HP is recomputed, not read.** The game keeps no max HP field, so Huddidor recomputes it
  from the game's own `Player.MaxHP()` formula (base HP, stage, marks, teeth, rune/trinket bonuses
  and giant mercenaries). An unusual effect the formula does not cover can make it differ from the
  game. `.venv\Scripts\python.exe tools\probe_maxhp.py` prints the computed value and its inputs
  once a second, so you can compare it with the game.
* The tutorial uses its own base HP, which Huddidor does not model.

## Tests

```
.venv\Scripts\python.exe -m unittest discover -s tests -t . -v
```

(or `tests\run_tests.bat`). No game is needed; the tests use fakes.

## Files

* `NOTICE`: upstream license status and attribution.
* `docs/superpowers/`: design spec and implementation plan.
