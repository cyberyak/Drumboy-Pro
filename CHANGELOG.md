# Changelog

Custom Drumboy Pro firmware by cyberyak (fork of [Randomwaves/Drumboy-Pro](https://github.com/Randomwaves/Drumboy-Pro)).

**Versioning: `<base>-cy.<build>`**, e.g. `1.01-cy.1` = stock Randomwaves 1.01 + cyberyak build 1.
- **base** comes from Randomwaves' own `kVersionMajor`/`kVersionMinor` in `Global.h`, so it follows upstream automatically. It is what the bootloader shows during an SD-card update (`V1.01`), so it never collides with an official version.
- **build** is the only content of `02 Software/Drumboy-Pro-App-H723/VERSION` (`cy.1`). Every merged PR that changes the firmware bumps it and adds an entry below. Merging a new upstream base keeps counting (e.g. `1.02-cy.7`).
- Update file: `Drumboy_Pro_Fw_01_01_cy01.bin`. On the device, the label `CYBERYAK 1.01-CY.1` appears in the top-right corner while the File menu is open.
- Releasing: merge to `dev`, then `git tag v1.01-cy.1 && git push origin v1.01-cy.1`. CI checks the tag matches the firmware version and publishes a GitHub Release with the SD-card package and this version's notes.

## [Unreleased]

The base moves from Randomwaves 1.01 to **1.11**. The build number is still `cy.9`, so the firmware reports `1.11-cy.9` and the update file is `Drumboy_Pro_Fw_01_11_cy09.bin`. Nothing in this section has run on the hardware yet: the device code was built for the device and checked in the simulator only. Not checked at all: the Generator with the per-layer loop lengths and the SYNTH layers of 1.11. The Generator still writes at most 64 beats per track, while stock 1.11 allows 128.

### Added
- **Watchdogs.** A hang used to leave the unit frozen until the power was switched off. Now it restarts by itself: after 20 s without a pass of the main loop, or after about 32 s when even the system tick has stopped (hardware watchdog). SD-card work feeds the watchdogs, so a long load or save is not taken for a hang.
- **Record of the last crash restart.** After a fault or a hang the unit restarts and keeps the kind of the restart and the place in the program. At the next start one line goes to `System/Crash.log` on the card, and GLOBAL · ABOUT shows a **LAST RESTART** line (for example `HANG AT 0801A2B4`) until the power goes off. With bootloader V2.00 a restart by the hardware watchdog leaves no record. Ideas from [MiguelMoraleja/Drumboy-Pro](https://github.com/MiguelMoraleja/Drumboy-Pro) and [daupuck/Drumboy-Pro-Moffe-Edition](https://github.com/daupuck/Drumboy-Pro-Moffe-Edition).
- Simulator: **gamepad support**. A connected controller (Sony DualSense first; Xbox and others too, hot-plugged) plays the panel: buttons and D-pad press keys, L1 / R1 switch layers to the pads and the page keys, L2 / R2 are MUTE and FILL, sticks nudge the knobs. The window title shows the controller and layer. The mapping can be changed in `gamepad.txt`; see `Simulator/README.md`.
- Simulator: **Cmd-L opens the LOAD list** from anywhere, on a slot that holds a project. In the list the Up / Down arrow keys skip the empty slots; a click on the panel key still steps one slot, as the device does. A plain F in the File menu no longer opens the plugin manager from the keyboard (Shift-F does). The firmware is unchanged.
- Simulator: **MCP server** for AI assistants (`Simulator/tools/mcp/`). An MCP client such as Claude Code can start the simulator, press keys, turn knobs, load a project, record audio and see the screen as a picture. One Python file with no dependencies; its README says how to register it.
- Plugin API: hook `PLUGIN_PROJECT_RESET`, called when File → NEW, or CLEAR of the loaded slot, blanks the project in memory. Nothing in the Stock build.

### Changed
- **Based on Randomwaves firmware 1.11** (was 1.01), which brings upstream V1.10 and V1.11 under the plugin host, the Generator and the simulator:
  - V1.10: SAMPLE and SYNTH layers, LFOs, parallel sends, filters, effects, reverb, 128-beat banks, the GLOBAL · DSP and ABOUT views, steadier SYNC IN / MIDI clock.
  - V1.11: the FX screens draw the sound going in and out, **the REV and EQ keys have changed places** (on a unit with the old legends the key printed "EQ" opens REVERB and the key printed "REV" opens EQ), the compressor's default threshold is −18 dB, and fixes for recorded fills, HP / LO MUTE, hanging MIDI notes and SD-card saves. Upstream's notes: `02 Software/Firmware/Release-Notes-V1.11.md`.
- **Project and drumkit files are in file format 2.** Files saved by 1.01 are converted at the first start ("[ n FILES CONVERTED ]"), with a copy of each old file in `System/Backup`. The conversion carries the Generator's CYBX block over. Converted files cannot be used with firmware older than V1.10; to go back, restore the backups.
- **The SD card needs the new screen images.** Since V1.10 the firmware reads `System/Image/*.bmp`; a card made for 1.01 has only the old `.rwi` files and the device reports a system file error. Replace the card's `System/Image` folder with `02 Software/Sd Card/System/Image`.
- The Generator's tables and work buffer moved from the fast memory (DTCM), which the 1.11 sound engine fills, to a new `SDRAM_PLUGIN` region in the external SDRAM.
- Plugin API: the `PLUGIN_FILE_SAVE` hook now returns whether its write succeeded.

### Fixed
- **Screen and keys frozen while the sound plays on** ([Randomwaves/Drumboy-Pro issue 1](https://github.com/Randomwaves/Drumboy-Pro/issues/1)). After an error on the keypad's I2C bus an interrupt could fire for ever and starve the main loop. Two changes: the error handler now stops the transfer that was left running (the cause), and the I2C3 / I2C4 interrupt handlers clear an event that no transfer owns (the guard). Ported from [derEremit/Drumboy-Pro](https://github.com/derEremit/Drumboy-Pro) and modelled on [MiguelMoraleja/Drumboy-Pro](https://github.com/MiguelMoraleja/Drumboy-Pro).
- Generator: **loading a File keeps the beats as saved.** On 1.11 a load rebuilt every bank the Generator had written into, which reset the LEVEL and the synth data (NOTE, GATE, ARP, TUNE) of all its beats.
- Generator: **ratchets play again and ghost notes are quiet again.** On 1.11 a generated ratchet came out as a single hit, and a ghost note played twice too loud.
- Generator: **File → NEW, CLEAR and every load start from a clean song.** Until now the Generator kept the data of the previous song: a hand-made beat could take the probability, condition and level of an old generated step (it dropped out at random or played quieter), CLEAR on the Generator page could paste a bank of the old song into the new project, and a File without Generator data kept the old locks and EVOLVE. The knob values, the seed and the history are kept on purpose.
- Generator: **EVOLVE leaves hand-made tracks alone and can be undone.** It could not tell a generated track from a hand-made one, so after loading a project made without the Generator it kept replacing two tracks every 4 or 8 bars, with no way back. Now it changes only tracks the Generator wrote, CLEAR brings back the bank as it was before EVOLVE began, and EVOLVE no longer stays switched on in the next song.
- Generator: **a save that cannot write the Generator data fails.** On a full card or a write error the save showed OK and replaced the slot with a cut-off file; the next load then played every step at 100 % without conditions, locks and settings. Now the save shows the error and the slot keeps its last complete file.

### Removed
- **`psychedelic`** visualizer plugin. On stock 1.11 the DSP state fills DTCM, and the visualizer's sine table and palette (4.6 KB) no longer fit comfortably beside it. Show mode stays in the plugin API; a `psychedelic = ...` line left in `plugins.txt` is ignored.

### Bootloader (not part of the SD-card update)
- The bootloader source is upstream's V2.00, which has the fail-safe update the fork carried before. Devices keep the bootloader they have; it changes only when flashed over SWD.

## [1.01-cy.9]

First release with the desktop simulator, the generator pages (GRIDS, EUCLID, STEP) and safety fixes ported from [daupuck/Drumboy-Pro-Moffe-Edition](https://github.com/daupuck/Drumboy-Pro-Moffe-Edition). It has none of the KeyStep FX work, which stays on `feature/keystep-fx`.

### Added
- **Desktop simulator** (macOS): the application firmware built for the host, with LCD, front panel (keyboard and mouse), audio, an SD-card image and a scripted test interface. See `02 Software/Drumboy-Pro-App-H723/Simulator/README.md` to build and run it.
- Simulator and build need no machine-specific paths: card images live in `~/Library/Application Support/DrumboySim` (override with `DRUMBOY_SIM_DATA`, `DRUMBOY_SIM_CARD`, `DRUMBOY_SIM_TEST_CARD`); the ARM toolchain comes from `ARM_TOOLCHAIN_DIR`, a `tools/` folder in or next to the checkout, or PATH.
- Everything listed under 1.01-cy.8 below (it was never released on its own).

### Fixed
- Instrument file names over 25 characters overflowed into the folder name and broke the path.
- A truncated or tiny WAV file could stall the device while loading.
- When the SD card is full, saving now shows the save error instead of losing data quietly (short reads and writes count as errors). A failed system or encoder preset save is retried.
- Other buffer overflows: deleting folders with long names, the SD debug text, an empty instrument name record.
- Generator: reloading a File puts swung and humanized generated beats back at their saved ticks before their probability, level and trig condition are matched to them, so those are no longer dropped.

### Bootloader (not part of the SD-card update)
- The update is now fail safe: the app is checked before the bootloader jumps to it; it never jumps after a failed erase, write or verify (it shows NO VALID APPLICATION and retries on the next boot); it refuses to erase sector 0; and writes are bounded to the app region. The Windows firmware packager no longer corrupts files. To get this, flash the bootloader over SWD.

## [1.01-cy.8]

Not released on its own; included in 1.01-cy.9. OXI-style drum features, part 1: generator pages, Grids-style map, Euclidean tracks, trig conditions.

### Added
- **Generator pages**: press **STYLE** in the generator to cycle GEN → GRIDS → EUCLID → STEP (FILL + STYLE still closes). The bottom line shows each page's keys.
- **GRIDS page**: kick, snare and hat tracks from a 3×3 map of patterns (own data), morphed by **X** (minimal → busy) and **Y** (straight → electro → broken). Knobs: X, Y, KICK / SNARE / HATS density, CHAOS, SWING, DYNAMICS. CHAOS varies the weaker hits per bar and gives borderline hits a probability, so the groove keeps changing from loop to loop; strong hits stay. Turning a knob updates GRIDS tracks live. GLOBAL generates, PASTE new seed, MUTE re-roll, LEFT/RIGHT history. Other roles keep the GEN engine.
- **EUCLID page**: per track E(pulses, steps) with rotation, rate (1/32, 1/16T, 1/16, 1/8T, 1/8, 1/4), velocity, evenly spread accents and probability for unaccented hits. Edits are live; the track is locked so GEN / GRIDS keep it. LEFT/RIGHT rotate, PASTE random, MUTE releases the track.
- **STEP page**: LEFT/RIGHT select a beat of the selected track (shown white in its lane); knob 1 **trig condition**, knob 2 probability, knob 3 level. Works on hand-made beats too. GLOBAL resets the step.
- **Trig conditions** (OXI / Elektron style): A:B (play on loop A of every B, B = 2–8), FILL / NOT FILL (FILL key held), FIRST / NOT FIRST (first loop after PLAY or RESET), PRE / NOT PRE (previous condition on the track). Conditional beats are drawn magenta.
- Each track remembers which engine made it (GEN, GRIDS, EUCLID); re-roll, history and EVOLVE use that engine. Undo also restores sources, locks and Euclid settings.

### Changed
- File extension block version 2 (GRIDS settings, track sources, Euclid settings, conditions). Version-1 Files still load.
- `PLUGIN_BEAT_GATE` gets the fill/ratchet repeat index: conditions and probability are decided once per beat, so ratchet repeats no longer drop out individually.

## [1.01-cy.7]

Generator: saving, single-track re-roll, history, EVOLVE.

### Added
- **Saved with the File**: File → SAVE appends a versioned, CRC-checked **CYBX extension block** after the stock EOF marker (per-step probability and velocity of generated beats, plus generator settings, seed, per-track re-roll salts, locks, role overrides, fill and evolve). Loading restores it. Stock firmware ignores the block (it never reads past its EOF); a stock save drops it but keeps the beats. Damaged blocks are reported and skipped.
- **MUTE**: re-roll only the selected track.
- **LEFT / RIGHT**: history of the last 8 generated patterns (settings, seed and per-track re-rolls).
- **REC**: EVOLVE every 4 or 8 bars while playing — a couple of unlocked tracks re-roll their per-bar details (new `mutation` value in the engine; the base groove stays). Runs with the generator page closed too.

### Fixed
- Loading a File with generated beats restores their **exact timing**: the stock loader snaps every beat to the quantize grid and stretches ratchets to the next beat, which dropped swing/humanize, made ratchets 4× longer and lost per-step probability/velocity (keyed to the original tick). The generator now puts its beats back from the extension block after the load.
- **Ratchets no longer run out**: every regenerate leaked the track's fill slots (stock `Bank::resetBeat()` never frees a fill), so after a few GLOBAL/PASTE presses tracks got no ratchets at all. The generator now frees a track's fills when it rewrites it.
- **Knobs 5–8** on plugin pages (generator, manager, show mode) turn as fast as knobs 1–4; they used the slow on/off resolution of the page underneath (3× more turning). Hook `PLUGIN_ENCODER_RESOLUTION`, compiled out in Stock.
- **SELECT** in the generator confirms `TRACK nn LOCKED` / `UNLOCKED` (it showed nothing until the help line came back).
- Manager: "PLUGIN AND FIRMWARE MANAGER" (the LCD font has no `&`).

### Changed
- Phrase fill moved from LEFT/RIGHT to **SONG**.
- Lanes are not redrawn behind the manager or show mode when EVOLVE changes a track (they are restored on exit).

## [1.01-cy.6]

Pattern generator.

### Added
- **Pattern generator**: hold FILL + press STYLE. Generates TECHNO, ELECTRO or BREAKBEAT patterns into the current song bank (kept in memory until File → SAVE; CLEAR undoes).
- **Track roles** from the instrument folder (factory library: Kick, Snare, Clap, Snap, Rim, HHClosed, HHOpen, Ride, Crash, Tom, Perc, Shaker, Tambourine, Conga, Bongo, Cowbell, Clave, Bass, Fx), keywords in user sample names, or the track number; per-track role override and lock.
- **Algorithm**: per style and role a 16-step weight map (density threshold), Euclidean overlays, percussion that fills the gaps left by kick/snare, a fixed per-seed groove plus per-bar variation, phrase fills (snare rolls, tom runs, kick drops, crash after the fill, open hat at the bar end), swing, humanize, accent/ghost dynamics, per-step probability and ratchets; trimmed to the stock 64-beat / 32-fill limits per track.
- **Per-step probability and velocity**, applied just before each beat plays; beat ticks are coloured by probability.
- Parameters shown in the top strip while the generator is open; the song lanes keep updating and PLAY/STOP/RESET keep working.

### Changed
- Plugin input capture split into input (manager, show mode, generator) and screen (manager, show mode); transport keys can pass through.
- Controller: `friend struct PluginAccess` for the generator; hooks for beat probability/velocity and beat colour (compiled out in Stock builds).

### Notes
- Upstream bug spotted: `layerSong_resetAllBeats()` contains `(menu = LAYER_SONG_MENU)` (assignment instead of comparison), so clearing the selected track can switch the screen to the Layer Song menu. The generator avoids that function.

## [1.01-cy.5]

Lua removed: native plugins only.

### Removed
- Lua 5.4 runtime, Lua plugin layer, the `hello`, `step_dots` and `fractal` scripts and the Lua documentation. Native plugins proved faster and simpler; `psychedelic` replaces the Lua fractal. Frees ~140 KB flash and the 96 KB Lua heap in DTCM.

### Fixed
- While the manager or a show plugin owns the keys, key **releases** now still reach the stock UI (only presses are captured), so modifier keys held while opening (e.g. FILL) no longer stay stuck.

## [1.01-cy.4]

Show mode and an audio-reactive fractal visualizer.

### Added
- **Show mode**: a plugin can take over the whole layer area (920×310 px, the 10 track rows). Start it from the Plugin & Firmware Manager with **SELECT** on a plugin marked `SELECT = SHOW`; **FILE** returns and the rows are redrawn with the stock row-drawing code. The sequencer keeps playing; keys and knobs go to the show plugin.
- **`fractal.lua`**: audio-reactive fractal tree. Each branch level belongs to a track (level 1 = track 1, …) and lights up in that track's colour on hits; the kick and the mix's bass make it grow, treble twists it, tracks 9–10 make it sway. All 8 knobs control it while showing: lean, size, spread, shape, detail (4–9 levels), reaction, glow time, colour; the turned knob's name and value appear briefly. It shows its frame time and lowers the detail automatically if frames get slower than 30 ms. Enable with `fractal = on`.
- **`psychedelic`** (built-in, native C++): full-screen, endlessly evolving psychedelic visuals in show mode — morphing Julia fractal with orbit-trap colouring and mirror tiling, flowing plasma, wave-warped fractal and a kaleidoscope, plus AUTO cycling; cosine colour palettes with continuous colour cycling. Kick/bass pulse zoom and brightness, snare jumps colours, treble shimmers. 8 knobs: mode, speed, zoom, colour speed, detail, reaction, symmetry, palette. Computed in square cells and streamed to the LCD a band at a time; block size adapts to keep it smooth. Enable with `psychedelic = on`.
- LCD driver: public `beginStream` / `streamPixel` / `endStream` (same bus sequence as the stock fill routine).
- **Audio tap**: output level, bass (<150 Hz) and treble (>2 kHz) peaks measured after every audio block (~200 float operations per 0.73 ms block), available to Lua as `audio.level()`, `audio.bass()`, `audio.treble()`.
- Lua: `on_show_frame()` / `on_show_start()` / `on_show_end()` callbacks, `screen.width()` / `screen.height()`, `screen.clear()` without arguments clears the drawing area; 50 ms budget per show frame (LCD lines are drawn pixel by pixel over the parallel bus); errors stay on screen for 15 s.

### Changed
- Lua `screen.*` coordinates and colours accept fractional numbers (rounded) and are clipped to the current drawing area (whole screen in `on_frame`, show canvas in `on_show_frame`).

## [1.01-cy.3]

Plugin & Firmware Manager.

### Added
- **Plugin & Firmware Manager**: in the File menu, press FILE again. It draws in the song lanes (restored on close) and owns keys and knobs while open; the sequencer keeps playing. Not available while recording.
- **Plugins page**: every built-in and Lua plugin with ON/OFF and RUNNING state; CENTER toggles; changes are written to `Plugins/plugins.txt` on close and apply after a restart.
- **Firmware page**: lists valid update files in a `Firmware/` folder on the SD card (e.g. stock 1.01 and cyberyak builds). CENTER twice copies the selected file to the SD root with a CRC check and restarts, so the bootloader installs it; the library copy is kept.
- Releases also attach the official stock package, so the `Firmware/` library can be filled from one release.

### Changed
- Plugin host takes the Controller (instead of its FIL) and separates "configured" from "running" plugins.
- Controller gains two read-only getters (`getActiveSongBank`, `isRecording`); stock keyboard/encoder dispatch and `lcd_update()` pause while the manager is open.

## [1.01-cy.2]

Lua script plugins.

### Added
- **Lua 5.4 plugins**: every `Plugins/*.lua` file on the SD card is a plugin, enabled in `plugins.txt` like the built-ins. Callbacks `on_load`, `on_step`, `on_note`, `on_key`, `on_encoder`, `on_midi_in`, `on_midi_out`, `on_frame`; API `screen.*`, `sys.millis/memory`, `print`. Reference: `Plugins/README.md`.
- Sandbox: no `io`/`os`/`require`/`load`/bytecode; per-script limits of 48 KB memory and 2 ms per event / 10 ms per frame / 300 ms to load. Errors stop only that script and are shown in red in the top strip; `print()` output is shown there too.
- Lua heap: 96 KB in DTCM (memory the stock firmware never used); about 20 KB per typical script.
- Example plugins `hello.lua` (template with every callback) and `step_dots.lua` (16 step dots in the top-right corner).
- `DRUMBOY_LUA` build option (on by default).

Cost versus 1.01-cy.1: +136 KB flash (Lua engine and float formatting), +2 KB main RAM.

## [1.01-cy.1]

First custom release, based on Randomwaves 1.01: a plugin-capable firmware with two built-in plugins. With no plugins enabled it behaves exactly like stock, apart from the build label.

### Added
- **Plugin host**: hooks (step, note, key, encoder, MIDI in/out), interrupt-safe event queue, plugins run in the main loop at ~30 fps with the stock UI's drawing state protected.
- **Plugins are switched on in `Plugins/plugins.txt`** on the SD card (`id = on|off`); a missing file means all plugins off.
- Built-in plugin **`cpu_meter`**: audio load (average/peak per block) and main-loop timing in the top-left strip. Measured 29.9% average / 32.2% peak with 10 tracks and effects.
- Built-in plugin **`hook_monitor`**: developer view of the latest events from every hook. Verified on device (MIDI not yet tested).
- Build label `CYBERYAK 1.01-CY.1` in the File menu (top-right corner).
- CMake/Ninja build and VS Code setup (no STM32CubeIDE needed). Presets: `Debug` (release build), `Stock` (identical to official firmware), `Release` (-Os).
- SD-card package script (byte-identical to the official package format).
- GitHub Actions build: artifacts on every push/PR, GitHub Release on version tags.

Cost versus stock: +3.0 KB flash, +1.7 KB RAM.
