# Features

A tour of what the cyberyak firmware adds to the stock Drumboy Pro. All screenshots come from the [simulator](simulator.md), which runs the same firmware. For release-by-release details, see the [CHANGELOG](../CHANGELOG.md).

This page describes the `dev` branch (base Randomwaves 1.11, `1.11-cy.9`, not released). What the stock 1.11 firmware itself brings (SAMPLE and SYNTH layers, LFOs, the new FX screens, the REV and EQ keys changing places) is in the [CHANGELOG](../CHANGELOG.md#unreleased) and in upstream's [release notes](../02%20Software/Firmware/Release-Notes-V1.11.md).

- [Pattern generator](#pattern-generator): GEN, GRIDS, EUCLID and STEP pages
- [Plugin & Firmware Manager](#plugin--firmware-manager)
- [CPU Meter and Hook Monitor](#cpu-meter-and-hook-monitor)
- [Plugin host](#plugin-host)
- [Fixes](#fixes)
- [Watchdogs and the crash record](#watchdogs-and-the-crash-record)

## Pattern generator

Hold **FILL** and press **STYLE** from any menu. The settings appear in the top strip, and the song lanes stay visible and update as you generate. **STYLE** goes to the next page, and **FILL + STYLE** or **FILE** closes the generator. Playback keeps running.

Generating changes the current song bank in memory only. To get the old pattern back, press **CLEAR** (undo) or reload the File. **File → SAVE** keeps the result, including the per-step probability, velocity and trig conditions the stock format can't store. Stock firmware of the same base still loads these Files. If the card is full or the write fails, the save shows the error and the slot keeps its last complete file (since base 1.11; before, such a save showed OK and left a cut-off file).

On every page: **UP/DOWN** or a layer key selects a track, **SELECT** locks it, **COPY** changes its role, **SONG** sets the phrase fill and **REC** sets EVOLVE, which re-rolls details every 4 or 8 bars while playing. EVOLVE changes only tracks the generator wrote and leaves hand-made tracks alone, **CLEAR** brings back the bank as it was before EVOLVE began. EVOLVE is saved with the File. **File → NEW**, **CLEAR** of the loaded slot and every load start the generator from a clean song: the locks, EVOLVE and the per-step data of the previous song are gone (a loaded File then brings its own back, if it has any), while the knob values, the seed and the history stay. Loading a File brings its beats back exactly as saved. The generator is not yet checked with the per-layer loop lengths and the SYNTH layers of base 1.11, and it writes at most 64 beats per track (stock 1.11 allows 128). Full reference: [Generator.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/Generator.md).

### GEN: style-based patterns for all tracks

![Generator GEN page](images/generator_gen.png)

Knobs: STYLE (techno, electro, breakbeat), DENSITY, VARIATION, SWING, HUMANIZE, DYNAMICS, PROBABILITY, RATCHET. **GLOBAL** generates, **PASTE** uses a new seed, **MUTE** re-rolls only the selected track, and **LEFT/RIGHT** step through the last 8 patterns.

### GRIDS: kick, snare and hats from an X/Y map

![Generator GRIDS page](images/generator_grids.png)

**X** goes from minimal to busy, **Y** from straight to electro to broken. KICK, SNARE and HATS set each density, and CHAOS varies the weaker hits from bar to bar. Turning a knob updates the tracks live.

### EUCLID: Euclidean rhythms per track

![Generator EUCLID page](images/generator_euclid.png)

E(pulses, steps) with rotation, rate (1/32 to 1/4, with triplets), velocity, evenly spread accents and probability for the hits without an accent. Edits are live, and the track is locked so GEN and GRIDS leave it alone.

### STEP: trig conditions, probability and level per beat

![Generator STEP page](images/generator_step.png)

**LEFT/RIGHT** select a beat, which shows white in its lane. Knob 1 sets its **trig condition**: A:B (play on loop A of every B), FILL / NOT FILL, FIRST / NOT FIRST, or PRE / NOT PRE. Beats with a condition are drawn magenta. This page works on hand-made beats too.

## Plugin & Firmware Manager

Press **FILE** to open the File menu, then press **FILE** again. The manager draws over the song lanes while playback continues.

| Plugins page | Firmware page |
|---|---|
| ![Manager, plugins page](images/manager_plugins.png) | ![Manager, firmware page](images/manager_firmware.png) |
| **GLOBAL** switches a plugin on or off, and the change applies after a restart. **SELECT** starts a plugin's show mode, if it has one (no built-in plugin does). Closing the manager saves `Plugins/plugins.txt`. | Lists the update files in the card's `Firmware/` folder. Press **GLOBAL** twice: the manager checks the file (header and CRC), copies it to the card root and restarts, and the bootloader installs it. Use it to switch between cyberyak builds and stock. |

Reference: [Manager.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/Manager.md).

## CPU Meter and Hook Monitor

![Rhythm menu with the CPU meter in the top-left strip](images/home_playing.png)

- **CPU Meter** (`cpu_meter`) shows the audio and main-loop load in the top-left strip, as in the screenshot above. It turns red above 80%, where clicks start. Measured on the device, all 10 tracks with effects use about 30% of the audio budget. Reference: [CpuMeter.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/CpuMeter.md).
- **Hook Monitor** (`hook_monitor`) is a developer tool. It shows the latest step, note, key, encoder and MIDI event on one line. Reference: [HookMonitor.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/HookMonitor.md).

## Plugin host

The firmware has hooks at the points that matter (steps, notes, beats about to play, keys, encoders, MIDI in and out, the audio output, frames, and File save and load), an event queue, and a show canvas a plugin can take over. Plugins are C++ classes compiled into the firmware and switched on in `plugins.txt`. With every hook compiled out (the `Stock` build), the plugin host adds nothing to the firmware: on base 1.01 that build was byte-identical to the official one. On base 1.11 it is the official source plus the fork's [fixes](#fixes) and [watchdogs](#watchdogs-and-the-crash-record), which are part of every build, so it is no longer byte-identical. To write a plugin, see the [plugin development guide](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/README.md).

## Fixes

Safety fixes ported from [daupuck/Drumboy-Pro-Moffe-Edition](https://github.com/daupuck/Drumboy-Pro-Moffe-Edition) (in 1.01-cy.9):

- Instrument file names over 25 characters no longer overflow into the folder name.
- A truncated WAV file can't stall the device.
- When the SD card is full, saving shows the save error instead of losing data quietly.
- The bootloader's update is fail-safe: it checks the app before jumping to it and never jumps after a failed write. This fix only reaches a device whose bootloader is flashed over SWD, because SD-card updates never change the bootloader.

On base 1.11 (the `dev` branch, not yet checked on the hardware):

- **Screen and keys frozen while the sound plays on** ([Randomwaves/Drumboy-Pro issue 1](https://github.com/Randomwaves/Drumboy-Pro/issues/1)). After an error on the keypad's I2C bus an interrupt could fire for ever and starve the main loop. The error handler now stops the transfer that was left running, and the I2C3 / I2C4 interrupt handlers clear an event that no transfer owns. Ported from [derEremit/Drumboy-Pro](https://github.com/derEremit/Drumboy-Pro) and modelled on [MiguelMoraleja/Drumboy-Pro](https://github.com/MiguelMoraleja/Drumboy-Pro).
- Generator: loading a File keeps the level and the synth data (NOTE, GATE, ARP, TUNE) of its beats, ratchets play as ratchets and ghost notes are quiet, a new or cleared project starts from a clean song, EVOLVE leaves hand-made tracks alone and can be undone, and a save that cannot write the generator data fails instead of showing OK. Details: [CHANGELOG](../CHANGELOG.md#unreleased).

## Watchdogs and the crash record

Since base 1.11, on the `dev` branch. **None of this has been checked on the hardware yet**: the code is built for the device, and the simulator has no watchdogs.

A hang used to leave the unit frozen until the power was switched off. Now it restarts by itself:

- A software watchdog restarts the unit when the main loop has not come round for 20 seconds, and keeps the place in the program where it was stuck.
- A hardware watchdog (about 32 seconds) restarts it when even the system tick has stopped.
- SD-card work feeds both, so a long load or save is not taken for a hang. They are off in the hardware test.

After a fault or a hang the unit keeps the kind of the restart (`HARD FAULT`, `HANG`, `WATCHDOG` and so on) and the address. At the next start:

- **GLOBAL · ABOUT** shows a **LAST RESTART** line, for example `HANG AT 0801A2B4`, until the power goes off. The line is there only when this run began with such a restart.
- One line is added to `System/Crash.log` on the SD card, for example `V1.11 HANG pc=0801A2B4 lr=0801A2B5 cfsr=00000000 hfsr=00000000 addr=00000000 count=1`. Without a card the record only shows on the About page. The `pc` value is the place in the program; a developer looks it up in the build's `.map` or `.elf` file, so send that line along with a bug report.

With bootloader V2.00 a restart by the hardware watchdog leaves no record, because that bootloader clears the reset flags before the firmware starts. Ideas from [MiguelMoraleja/Drumboy-Pro](https://github.com/MiguelMoraleja/Drumboy-Pro) and [daupuck/Drumboy-Pro-Moffe-Edition](https://github.com/daupuck/Drumboy-Pro-Moffe-Edition).
