# Korridor — Player Health HUD

## Objective

Create a standalone quality-of-life mod that improves player health
visibility during combat.

The game's native health globe is positioned in the bottom-left corner,
making it difficult to monitor health while focusing on combat.

Introduce a centrally positioned player health frame inspired by
MMORPG unit frames, using an infernal shrine aesthetic that matches
Korridor's dungeon environment.

This mod should be strictly read-only with respect to game memory.
It should not modify gameplay, difficulty, or balance.

## 1. Existing Code References

Reference the existing KORRIBRR implementation for:

- Game process attachment.
- Game state detection.
- Current and maximum health detection.
- Transparent overlay rendering.
- Game window positioning and resizing.
- Low-health warning detection.
- Warning animation and sound playback.
- Asset loading and caching.

Reuse and simplify existing functionality where appropriate.

The new mod must operate independently of KORRIBRR.

## 2. Assets

Use the supplied PNG assets:

| Asset | Purpose |
|---|---|
| infernal_horned_skull_health_bar_ui.png (supplied as `assets/pngs/bar.png`) | Decorative shrine frame |
| ember_cracked_obsidian_health_bar.png (supplied as `assets/pngs/empty.png`) | Empty health bar trough |
| infernal_molten_lava_health_bar.png (supplied as `assets/pngs/health.png`) | Current health fill |
| glowing_molten_health_bar.png (supplied as `assets/pngs/glow.png`) | Recent damage trail |

Rename assets for clarity within the new project:

    assets/
        health_frame.png
        health_empty.png
        health_fill.png
        health_damage.png

Requirements:

- Preserve PNG transparency.
- Preserve the aspect ratio of the decorative frame.
- Crop unnecessary transparent padding from bar assets as needed.
- Determine appropriate inner bar bounds relative to the frame.
- Keep the health fill inside the decorative frame.
- Avoid covering the skull, bones, banners, and other ornaments.
- Do not bake health values or other text into the assets.
- Load and cache assets at startup.
- Cache resized assets when the window dimensions or scale change.

The supplied images may require cropping and alignment adjustments
before they can be composed together correctly.

## 3. Positioning and Dimensions

- Position the HUD in the upper-center of the game window.
- Center the HUD horizontally.
- Default vertical position approximately 12% from the top.
- Default width approximately 20% of the game window width.
- Preserve the aspect ratio when scaling.
- Leave sufficient space above the frame for the low-health warning.
- Maintain a static position throughout gameplay.
- Follow the game window when it is moved or resized.
- Avoid obstructing important combat areas.

The native health globe should remain unchanged.

## 4. Health Bar Rendering

Display the player's current health as a continuous horizontal bar.

Calculate the health fraction using:

    health_fraction = clamp(current_hp / max_hp, 0.0, 1.0)

Rendering order, from back to front:

1. Decorative shrine background.
2. Empty health bar trough.
3. Recent damage trail.
4. Current health fill.
5. Threshold markers.
6. Health text.

If decorative foreground elements overlap the bar area, use appropriate
masking or separate foreground layers to preserve the artwork.

### Fill Behavior

- Full health fills the entire available bar width.
- Health loss reduces the fill from right to left.
- Healing increases the fill from left to right.
- Clip the full-width texture rather than stretching it to represent
  the current health percentage.
- Keep the texture scale consistent at all health levels.
- Never render the fill outside the available bar bounds.
- Display an empty bar at zero health.

Current health should update immediately without animation delays.

## 5. Health Text

Display current health, maximum health, and health percentage
centered within the health bar.

Example:

    630 / 900 (70%)

Requirements:

- Use the existing thematic KORRIBRR font where appropriate.
- Use bold ivory or white text.
- Apply a dark outline or shadow for readability.
- Display health values as whole numbers.
- Display the health percentage as a whole number.
- Keep the text centered regardless of the fill percentage.
- Ensure text remains readable over both filled and empty portions.

## 6. Health Threshold Indicators

Use subtle visual markers at:

- 50% health.
- 20% health.

The markers should help the player quickly recognize approaching
danger thresholds without reading the numerical health value.

Health states:

| Health Range | State |
|---|---|
| 50% and above | Normal |
| 20% to below 50% | Danger |
| Below 20% | Critical |

Visual behavior:

- Normal: Standard blood-red health fill.
- Danger: Subtle amber glow around the health bar.
- Critical: Stronger red glow around the health bar.

Preserve the supplied red health fill texture across all health states.

Avoid continuous flashing or aggressive animations.

## 7. Recent Damage Trail

Add a secondary health fill representing recently lost health,
similar to health bars in fighting games and action RPGs.

Use the supplied gold-orange damage trail PNG.

### Behavior

When the player takes damage:

- Immediately update the current health fill.
- Temporarily retain the previous health level in the damage trail.
- After a short delay, smoothly reduce the damage trail until
  it matches the current health fill.

Example:

    Previous HP: 900
    Current HP:  630

    Current health fill: 70%
    Damage trail:       100%, decreasing toward 70%

Suggested timing:

- Initial hold: 250 milliseconds.
- Drain duration: 600 milliseconds.

Additional requirements:

- New damage during an existing animation should restart the
  hold period from the currently displayed trail value.
- Do not queue individual damage animations.
- Healing must never leave the damage trail below current health.
- Reset the damage trail when starting a new run.
- Reset or synchronize the trail when maximum health changes.
- Use real-world time rather than scaled game time.
- Animation must be non-blocking.

## 8. Low-Health Warning

Port the existing KORRIBRR low-health warning functionality.

Display the following warning above the health frame:

    MOVE!

Requirements:

- Large thematic font.
- Bright infernal red or orange.
- Dark outline for readability.
- Brief pulse followed by a smooth fade.
- Play the existing warning sound once.
- Default warning duration of 2 seconds.
- Position relative to the health frame.

### Trigger and Rearming

- Trigger when health falls below 50%.
- Rearm when health recovers to at least 60%.
- Do not repeatedly trigger while health remains low.
- Do not repeatedly trigger when health fluctuates around 50%.
- Reset the alert state when a new run begins.
- Preserve alert state across pauses and upgrade selections.
- Do not trigger warnings in menus or after death.

The persistent health frame communicates the player's current
danger level after the temporary warning disappears.

Do not introduce a separate critical-health audio alert in V1.

## 9. Configuration

Use a simple INI configuration file.

    [hud]
    enabled = true
    scale = 1.0
    x = 0.5
    y = 0.12
    show_hp = true
    show_percentage = true
    show_threshold_markers = true

    [damage_trail]
    enabled = true
    hold_duration = 0.25
    drain_duration = 0.6

    [low_health_alert]
    enabled = true
    threshold = 0.5
    recovery_threshold = 0.6
    duration = 2.0
    sound = true

Position values are normalized relative to the game window.

- x: Horizontal center of the frame.
- y: Top edge of the frame.
- scale: Multiplier applied to the default frame dimensions.

Validate configuration values and use sensible defaults when
optional properties are missing.

## 10. Gameplay State and Visibility

- Display the health frame during active runs.
- Support both regular combat and boss fights.
- Keep the health frame visible during in-run pauses and selections.
- Suspend damage animations and warning playback outside combat.
- Hide the HUD in the main menu and after a run ends.
- Hide the HUD when the game is minimized or unfocused.
- Do not render stale health values when game memory is unavailable.
- Automatically reconnect when the game process restarts.
- Close the overlay when the script terminates.

## 11. Architecture

Keep responsibilities separated:

- Game state and memory reading.
- Health state management.
- Damage trail animation.
- Low-health alert state management.
- Overlay rendering.
- Configuration and asset management.

Reuse the existing KORRIBRR architecture where practical.

Keep health calculations, alert transitions, and animation logic
independent of the rendering implementation so they can be unit tested
without launching the game.

## 12. Implementation Constraints

- Read-only game memory access.
- No gameplay modifications.
- No game speed modifications.
- No gem or stat modifications.
- No configuration editor.
- No interactive overlay controls.
- Overlay must be click-through.
- Overlay must not steal focus or intercept input.
- Avoid unnecessary dependencies.
- Avoid unnecessary memory reads.
- Avoid recreating overlay windows or image assets each update.
- Use monotonic time for animations and warning durations.
- Maintain compatibility with KORRIBRR when both mods are running.

## 13. Testing

Add unit tests covering:

- Health fraction calculations.
- Zero, full, and partial health.
- Invalid and unavailable health values.
- Maximum health changes.
- Health threshold boundaries.
- Damage trail initialization.
- Damage trail hold and drain behavior.
- Consecutive damage events.
- Healing during damage trail animations.
- Low-health alert triggering.
- Low-health alert rearming.
- Health fluctuations around the warning threshold.
- New run state resets.
- Configuration validation.

Manual in-game testing should verify:

- Asset alignment and transparency.
- Health fill accuracy.
- Text readability at different resolutions.
- Overlay positioning and scaling.
- Damage trail responsiveness.
- Warning visibility and sound playback.
- Behavior during bosses, pauses, and selections.
- Compatibility with KORRIBRR.
- No noticeable gameplay performance degradation.

## 14. Acceptance Criteria

- A thematic health frame appears in the upper-center of the game.
- Current and maximum health are accurately displayed.
- Health percentage is accurately displayed.
- The health bar visually represents the player's current health.
- Recent damage is represented by a temporary gold-orange trail.
- Low and critical health states are visually distinguishable.
- The MOVE! warning triggers once per low-health event.
- Health recovery correctly rearms the warning.
- The overlay follows game window movement and resizing.
- All assets are properly aligned and cached.
- The mod operates independently of KORRIBRR.
- No game memory is modified.

## Out of Scope for V1

- Additional player statistics.
- Character portraits.
- Enemy or boss health bars.
- Buff and debuff tracking.
- Combat statistics.
- Multiple HUD themes.
- Drag-and-drop positioning.
- Gameplay modifications.
