# Drumboy Pro: cyberyak firmware

Custom firmware for the [Randomwaves Drumboy Pro](https://www.randomwaves.io) groovebox, built on the official open-source firmware. It adds a pattern generator, a plugin system with a built-in manager and a desktop simulator. With every plugin switched off it behaves like stock, apart from the fork's fixes.

**Latest release:** [1.01-cy.9](https://github.com/cyberyak/Drumboy-Pro/releases/latest) · [Install guide](docs/getting-started.md) · [Documentation](docs/README.md) · [Changelog](CHANGELOG.md)

**On the `dev` branch, not released yet:** the firmware is based on Randomwaves **1.11** and reports `1.11-cy.9`. It was built for the device and checked in the simulator only, not on the hardware. What changed: [Changelog → Unreleased](CHANGELOG.md#unreleased). This README and the docs describe `dev`; where the 1.01-cy.9 release differs, they say so.

![The firmware running in the desktop simulator](docs/images/simulator_panel.png)

## What's new

| | |
|---|---|
| ![Pattern generator, GRIDS page](docs/images/generator_grids.png) | ![Pattern generator, STEP page with trig conditions](docs/images/generator_step.png) |
| **Pattern generator:** style-based patterns (GEN), a Grids-style X/Y map (GRIDS), Euclidean rhythms (EUCLID), and per-beat trig conditions, probability and level (STEP). Undo, history, EVOLVE, and everything is saved with your File. | **Trig conditions** in the style of Elektron and OXI: A:B, FILL, FIRST, PRE and their opposites. They work on generated and hand-made beats. |
| ![Plugin & Firmware Manager, plugins page](docs/images/manager_plugins.png) | ![Plugin & Firmware Manager, firmware page](docs/images/manager_firmware.png) |
| **Plugin & Firmware Manager:** switch plugins on and off without editing files on the card. | **Firmware page:** install any firmware from the SD card, stock included, without a computer. |

Also:
- **Desktop simulator** for macOS: the real firmware with the front panel, sound and scripted tests. On `dev` it can also be played with a gamepad and driven by an AI assistant through an MCP server. See [Simulator](docs/simulator.md).
- **CPU Meter** and **Hook Monitor** plugins, and a plugin host with hooks for steps, notes, keys, knobs, MIDI and audio.
- **Safety fixes** ported from [daupuck's fork](https://github.com/daupuck/Drumboy-Pro-Moffe-Edition), for long file names, truncated WAVs, full SD cards and a fail-safe bootloader update.
- **A restart instead of a freeze** (on `dev`, not yet checked on the hardware): a fix for the screen and keys freezing while the sound plays on, two watchdogs that restart a hung unit, and a record of the last crash restart (`System/Crash.log` on the card and a **LAST RESTART** line on GLOBAL · ABOUT). See [Features → Fixes](docs/features.md#fixes).
- A `Stock` build: the official source plus the fork's fixes, without the plugin host and the version label. On base 1.01 it was byte-identical to the official firmware, which showed the hooks change nothing. On base 1.11 it no longer is, because the watchdogs, the crash record and the I2C fix are part of every build.

More in the [feature tour](docs/features.md).

## Install

1. Download `Drumboy_Pro_Fw_01_01_cy09.bin` from the [latest release](https://github.com/cyberyak/Drumboy-Pro/releases/latest).
2. Copy it to the root of the SD card. It must be the only firmware file there.
3. Optional: copy `plugins.txt` to `Plugins/plugins.txt` on the card to switch plugins on.
4. Power-cycle. The File menu then shows `CYBERYAK 1.01-CY.9` in the top-right corner.

To go back to stock, do the same with the official `Drumboy_Pro_Fw_01_01.bin` (attached to every release), or use the manager. Back up your SD card first. Details: [Getting started](docs/getting-started.md).

A build of `dev` (base 1.11) is not in any release: [build it](docs/development.md#building) to get `Drumboy_Pro_Fw_01_11_cy09.bin`. It shows `CYBERYAK 1.11-CY.9`, converts the Files and drumkits on the card to a new format at its first start and needs the new screen images in `System/Image` on the card. Read [Moving to base 1.11](docs/getting-started.md#moving-to-base-111) before installing it.

## Documentation

| | |
|---|---|
| [Getting started](docs/getting-started.md) | Install, update, go back to stock, SD card layout, key names |
| [Features](docs/features.md) | A tour of everything above, with screenshots |
| [Simulator](docs/simulator.md) | Run and test the firmware on a Mac: window, gamepad, scripted tests, MCP server |
| [Development](docs/development.md) | Build, version, release, memory budget, known issues |
| [Plugin development guide](02%20Software/Drumboy-Pro-App-H723/Core/Plugin/README.md) | Write your own plugin |

## Status

- **Released:** 1.01-cy.9, the first release with the simulator, the generator pages and the safety fixes.
- **On `dev`, not released:** the move to Randomwaves 1.11 (`1.11-cy.9`) with the freeze fix, the watchdogs, the crash record, the simulator gamepad and MCP server, and five Generator fixes. Not checked on the hardware yet. The Generator is not checked with the per-layer loop lengths and the SYNTH layers of 1.11.
- **In progress:** KeyStep Pro MIDI FX on [`feature/keystep-fx`](https://github.com/cyberyak/Drumboy-Pro/tree/feature/keystep-fx). It isn't in any release yet.

## Credits

Drumboy Pro hardware and firmware by [Randomwaves](https://www.randomwaves.io), released under the [MIT License](LICENSE). This fork is unofficial and not supported by Randomwaves. Safety fixes ported from [daupuck/Drumboy-Pro-Moffe-Edition](https://github.com/daupuck/Drumboy-Pro-Moffe-Edition). The freeze fix is ported from [derEremit/Drumboy-Pro](https://github.com/derEremit/Drumboy-Pro) and modelled on [MiguelMoraleja/Drumboy-Pro](https://github.com/MiguelMoraleja/Drumboy-Pro), whose fork also gave ideas for the watchdogs and the crash record. Upstream: [Randomwaves/Drumboy-Pro](https://github.com/Randomwaves/Drumboy-Pro).

---

<details open>
<summary><b>Original Randomwaves README</b>, unchanged from <a href="https://github.com/Randomwaves/Drumboy-Pro">Randomwaves/Drumboy-Pro</a></summary>

# Drumboy Pro

📖 **[Developer Wiki](https://www.randomwaves.io/drumboy-pro/drumboy-pro-wiki.html)** — full hardware specs, schematics walkthrough, firmware architecture, DSP internals, and memory map.

**An open-source hardware groovebox** — sequencer, sampler, and DSP effects engine built around an STM32H723 (Cortex-M7 @ 550 MHz), with a 540×960 touch-free color display, 42 keys, 8 rotary encoders, and full MIDI/Sync I/O.

This repository holds the complete hardware design (KiCad) and firmware (STM32CubeIDE / C++) for Drumboy Pro, released by [Randomwaves](https://randomwaves.io) as an open hardware/software project.

![Drumboy Pro](<01 Hardware/Drawing/Drumboy Pro.png>)

---

## Overview

The MCU sits at the center of six subsystems: an NT35510 display driven over a 16-bit parallel GPIO bus, 16 MB of external SDRAM for sample streaming, an SGTL5000 audio codec over I2S/I2C, a microSD card for storage, a control surface fanned out over six MCP23017 I/O expanders, and external connectivity (MIDI, Sync, USB-C power).

| | |
|---|---|
| **MCU** | STM32H723ZGT6 — Cortex-M7 @ 550 MHz (VOS0), LQFP-144 |
| **Display** | NT35510, 540×960, 16-bit parallel |
| **SDRAM** | 16 MB (IS42S16800J-7TL-TR), FMC bus |
| **Audio codec** | SGTL5000 — I2S3 audio / I2C3 control |
| **Storage** | microSD (TF-01A), SDMMC2, FAT filesystem |
| **Control surface** | 42 keys, 42 LEDs, 8 rotary encoders — 6× MCP23017 over I2C |
| **Connectivity** | MIDI In/Out, Sync In/Out, USB-C power |
| **Flash** | 1024 KB, split between bootloader and application |

## Features

- **10 layers**, each a **SAMPLE** or a **SYNTH** voice (10 synth engines with AD envelope, GATE / SLIDE / ARP), switchable at any time
- **10 LFOs** (shape, invert, jitter) assignable to layer, filter, effect and synth parameters (sampled at note-trigger time)
- **Parallel per-layer sends** to FILTER 1 / 2, EFFECT 1 / 2 and REVERB, then a 6-band master EQ, pan, low-pass and a look-ahead limiter
- **Multimode filters** (6 / 12 / 24 dB, LP / HP / BP / BS) with drive, envelope and mix
- **9 effect types** per send slot: Delay, Chorus, Flanger, Phaser, Compressor, Expander, Overdrive, Distortion, Bitcrusher (oversampled drive / distortion)
- **True-stereo Freeverb-style reverb** with low cut, pre-delay and surround width
- **Sequencer** with 5 song banks per layer, 128 beats per bank, per-beat tune and synth data, and algorithmic complex-fill generation
- **GLOBAL · DSP** overview of the whole signal chain and LFOs, **GLOBAL · ABOUT** with firmware / hardware version and card usage
- **MIDI In/Out** (opto-isolated input) and **Sync In/Out** for external clock/gate sync
- **SD-card firmware updates** via a dedicated bootloader with CRC-32 verified staged writes
- 100 project and 100 drumkit slots; files from older firmware are converted at the first start (backup in `System/Backup`)
- Fully open hardware (KiCad) and firmware (C/C++ against the STM32 HAL) — no CMSIS-DSP or external DSP library, all hand-rolled biquad/delay-line DSP on the Cortex-M7 FPU

## Repository structure

```
01 Hardware/
  Main/       KiCad project — main board (Drumboy_Main)
  Top/        KiCad project — top/control-surface board (Drumboy_Top)
  Drawing/    Mechanical drawings, enclosure models, graphics, fonts

02 Software/
  Drumboy-Pro-Boot-H723/   Bootloader V2.00 — STM32CubeIDE project
  Drumboy-Pro-App-H723/    Application firmware V1.11 — STM32CubeIDE project (common/: code shared with the
                           other Randomwaves instruments: LCD, panel graphs, menu tabs)
  Firmware/                 Firmware V1.11: update file, release notes, application binary, update file builder
  Sd Card/                  Reference SD card contents (samples, presets, first 5 projects and drumkits, system images)
```

### Related repositories

Firmware is split into two independently-built projects that share one flash device — a bad application build can never brick the update path:

| Project | Responsibility |
|---|---|
| [Drumboy-Pro-Boot-H723](https://github.com/Randomwaves-Team/Drumboy-Pro-Boot-H723) | Checks the SD card for a firmware package, validates and programs it, then jumps to the application |
| [Drumboy-Pro-App-H723](https://github.com/Randomwaves-Team/Drumboy-Pro-App-H723) | The sequencer, DSP engine, UI, and all runtime behavior |

## Hardware

Designed in **KiCad 7**. Open `01 Hardware/Main/Drumboy_Main.kicad_pro` for the main board, or `01 Hardware/Top/Drumboy_Top.kicad_pro` for the control-surface board. All third-party symbols, footprints, and 3D models are vendored under each project's `Library/` folder.

Mechanical design (enclosure and 3D model) lives in `01 Hardware/Drawing/` as **Rhinoceros 8** files — `Drumboy Pro 2D.3dm` and `Drumboy Pro 3D.zip` (zipped to keep it under GitHub's file size limit; unzip to get the `.3dm`).

A full BOM is generated from KiCad at `production/bom.csv`. See the [wiki](https://www.randomwaves.io/drumboy-pro/drumboy-pro-wiki.html) for the annotated schematic walkthrough, clock tree, power-domain isolation scheme, and key component reference.

## Firmware

Current version: **firmware V1.11** ([release notes](<02 Software/Firmware/Release-Notes-V1.11.md>)) for the **Ver 09** board (hardware files in this repository). Built with
**STM32CubeIDE**, written in C/C++ against the STM32 HAL.

- Bootloader owns flash sector 0 (`0x08000000`–`0x0801FFFF`; V2.00 keeps a version record in its last 32 bytes)
- Application owns sectors 1–7 (`0x08020000`–`0x080FFFFF`), with the vector table relocated at startup

### Updating to V1.11 from the SD card

> **REV and EQ keys swapped:** on a unit with the old key legends, after the update the key printed "EQ" opens REVERB
> and the key printed "REV" opens EQ.

1. Copy `02 Software/Firmware/Drumboy_Pro_Fw_01_11.bin` to the root of the SD card.
2. Only when updating from firmware older than V1.10: replace the card's `System/Image` folder with
   `02 Software/Sd Card/System/Image`. Since V1.10 the screen images are read as `.bmp` files (the earlier `.rwi` files
   are no longer used; without the new images the device reports a system file error).
3. Switch the device on: the bootloader checks the file (header, size, CRC-32), writes it and starts V1.11. The update
   file is then moved to `System/Firmware`.

Project and drumkit files of V1.10 load as before. Files from firmware older than V1.10 are converted at the first start
("[ n FILES CONVERTED ]"); a copy of each old file is kept in `System/Backup/File` and `System/Backup/Drumkit`. Converted
files cannot be used with firmware older than V1.10 (to go back, restore the backups).

The update file works with the bootloader shipped on the devices. `Drumboy-Pro-Firmware-Builder.cpp` makes the update
file from `Drumboy-Pro-App-H723.bin` (header, version, size, CRC-32; payload padded to 32-byte flash words).

### Bootloader V2.00

The bootloader source here is **V2.00**, tested on a Ver 09 board and used on new units. Units shipped earlier keep
their bootloader, which cannot be updated from the SD card. The update file format is the same for both. New in V2.00:

- application check before the jump ("NO FIRMWARE" screen instead of a dark screen)
- an interrupted or failed update is written again at the next start with the card in; with several files, the highest version is taken
- SD card errors are retried, a card that does not answer no longer stops the start-up, and a card that is not FAT32 is reported
- an error screen after a hardware fault
- a version record for the application

To flash over SWD, wire an ST-Link V2 to the board's `SWDIO` (PA13), `SWCLK` (PA14), and `GND` pins, then build and flash from STM32CubeIDE. See the wiki's [Build, Flash & Debug](https://www.randomwaves.io/drumboy-pro/drumboy-pro-wiki.html) section for details.

## License

Released under the [MIT License](LICENSE).

## Community

- 💬 [Discord community](https://discord.gg/5atevNH6UU) — join the discussion
- 🌐 [randomwaves.io](https://www.randomwaves.io)
- ✉️ [hello@randomwaves.io](mailto:hello@randomwaves.io)

</details>
