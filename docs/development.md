# Development

How to build, version and release the cyberyak firmware, and what to watch for when changing it. To write a plugin, see the [plugin development guide](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/README.md). To test without a device, see [Simulator](simulator.md).

## Building

Requirements:
- CMake on PATH.
- Ninja, on PATH or the copy the STM32 VS Code extension bundles under `~/Library/Application Support/stm32cube/bundles/` (`cmake/find_ninja.cmake` finds it).
- The [Arm GNU toolchain](https://developer.arm.com/downloads/-/arm-gnu-toolchain-downloads) 14.2 (`arm-none-eabi`).

`cmake/arm-none-eabi.cmake` looks for `arm-none-eabi-gcc` in this order:

1. `ARM_TOOLCHAIN_DIR` (`-DARM_TOOLCHAIN_DIR=…` or an environment variable): the unpacked toolchain folder that contains `bin/`.
2. `arm-gnu-toolchain-*-arm-none-eabi` in `tools/` inside the repo, or in `tools/` next to the checkout (handy with several worktrees side by side).
3. `PATH`.

In VS Code, `.vscode/settings.json` runs CMake through `cube-cmake`, the STM32 extension's wrapper for its bundled CMake. No tool versions or paths are written in the repo.

```sh
cd "02 Software/Drumboy-Pro-App-H723"
cmake --preset Debug          # add --fresh after changing option defaults
cmake --build --preset Debug
```

| Preset | What it builds |
|---|---|
| `Debug` | The release firmware (-Ofast, the same flags as the official build) with plugins and the label |
| `Stock` | `DRUMBOY_PLUGINS=OFF`, `DRUMBOY_BRANDING=OFF`: the official source plus the fork's core fixes, without the plugin host and the label. On base 1.01 it was byte-identical to the official firmware. On base 1.11 it is not, because the watchdogs, the crash record and the I2C fix are not behind `DRUMBOY_PLUGINS`. To check that a hook changes nothing, compare two `Stock` builds, before and after the change |
| `Release` | An -Os variant |
| `Simulator` | The macOS host build, see [Simulator](simulator.md) |

The post-build step (`cmake/make_firmware_package.py`) writes the SD-card package next to the `.elf`. Its header is `RW_DRUMBOY_PRO_FIRMWARE ` plus the version, size and CRC32, followed by the image.

| Option | Default | Effect |
|---|---|---|
| `DRUMBOY_PLUGINS` | ON | Plugin host, hooks, manager, generator and built-in plugins. When off, every hook macro compiles to nothing |
| `DRUMBOY_BRANDING` | ON | The `CYBERYAK <version>` label in the File menu |

The bootloader (`02 Software/Drumboy-Pro-Boot-H723`) has no CMake build yet. Build and flash it over SWD from STM32CubeIDE with an ST-Link wired to `SWDIO` (PA13), `SWCLK` (PA14) and `GND`. Since the move to base 1.11 its source is upstream's V2.00, which has the fail-safe update the fork carried before. An SD-card update never changes the bootloader, so devices keep the one they have.

## Versioning

`<base>-cy.<build>`, e.g. `1.01-cy.9` = Randomwaves 1.01 + cyberyak build 9. On `dev` the base is 1.11, so the firmware reports `1.11-cy.9`: the base moved, the build number has not been bumped yet.

- **base** comes from `kVersionMajor` / `kVersionMinor` in `Core/Library/Global/Global.h`, which is Randomwaves' own version. The bootloader shows only this, so a cyberyak build never looks like a different official version.
- **build** is the only content of `02 Software/Drumboy-Pro-App-H723/VERSION` (`cy.9`). Every merged firmware change bumps it and adds a `CHANGELOG.md` entry.
- Package name: `Drumboy_Pro_Fw_01_01_cy09.bin` (on base 1.11: `Drumboy_Pro_Fw_01_11_cy09.bin`).
- On the device: `CYBERYAK 1.01-CY.9` (on base 1.11: `CYBERYAK 1.11-CY.9`) in the top-right corner while the File menu is open.

## Branches and releasing

| Branch | Holds |
|---|---|
| `main` | Upstream Randomwaves, untouched |
| `dev` | What gets released: everything merged, built by CI and checked in the simulator. Base 1.11 has not been checked on the hardware yet |
| `feature/*` | Work in progress, e.g. `feature/keystep-fx` (KeyStep Pro MIDI FX), kept out of releases until it's ready |
| `release/<version>` | The state a release was cut from |

To release:

1. Merge the feature branches into `dev` (PR), bump `VERSION` and add the changelog entry. The entry must be under a heading with the version, `## [1.11-cy.10]` for the tag `v1.11-cy.10`: rename `## [Unreleased]` to it.
2. Run the simulator tests (`Simulator/tools/run_tests.sh`) and, ideally, try the package on a device.
3. Tag the version, e.g. `git tag v1.01-cy.9 && git push origin v1.01-cy.9`.
4. CI (`.github/workflows/build.yml`) first checks that `CHANGELOG.md` has a section for the tag and that the official firmware of the same base (`02 Software/Firmware/Drumboy_Pro_Fw_01_11.bin` on base 1.11) is in the repository, and stops with a message before building if either is missing. Then it builds the `Debug` preset, checks the tag matches the firmware version, and publishes a GitHub Release with the package, that official firmware file, the `Plugins/` files and the changelog section as the notes.

On a push to `dev` or a pull request CI builds the `Debug` and `Stock` presets and keeps the packages as a workflow artifact. Nothing is published.

## Memory and CPU budget

| Resource | Notes |
|---|---|
| Flash | Application 896 KB (the bootloader is in sector 0). A `Debug` build of 1.11-cy.9 uses about 824 KB (90%) |
| RAM_D1 (320 KB) | ~95% used (93% by the `Stock` build of base 1.11). Avoid new large buffers here |
| DTCM (128 KB) | Since stock V1.10 filled by the DSP state (about 8 KB left), CPU only (no DMA). Only small, speed-critical plugin tables: `__attribute__((section(".DTCMRAM")))` |
| SDRAM (16 MB) | Samples, system images. 224 KB at 0xC0F80000 are the fork's plugin region for large tables: `__attribute__((section(".SDRAM_PLUGIN")))` |
| Audio CPU | 29.9% average / 32.2% peak measured with 10 tracks and effects on base 1.01. Not measured on base 1.11 yet |

## Extension block in Files (`.rwf`)

Since 1.01-cy.7, File → SAVE appends a **CYBX block** after the stock `EOF` marker. Stock firmware reads fixed sections and stops at `EOF`, so it still loads these files. A stock save drops the block but keeps the beats. For the layout and contents, see [Generator.md → File format](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/Generator.md#file-format-cybx-block).

On base 1.11 the stock file is in format 2. The conversion of a 1.01 File at start-up carries the CYBX block over, and old-format copies go to `System/Backup/File` and `System/Backup/Drumkit`. "Stock still loads these files" holds for stock of the same base: a format 2 file does not load on firmware older than V1.10. `PLUGIN_FILE_SAVE` returns whether the block was written in full, and a save that cannot write it fails and keeps the slot's last complete file.

## Watchdogs and the crash record

On base 1.11 (not yet checked on the hardware) the application starts two watchdogs after `Controller::initialize`, never in the hardware test: a software one that restarts the unit after 20 s without a pass of the main loop (`kWatchdogHangMs`), and the hardware IWDG at about 32 s for the case when the system tick has stopped too. The SD driver feeds both while it works. New code that keeps the main loop busy for seconds outside the SD driver has to call `watchdog_feed()` as well, or it will be taken for a hang.

`Core/Src/crash_log.c` (`Core/Inc/crash_log.h`) keeps the kind of the restart and the fault registers across the reset; at the next start `main.cpp` appends one line to `System/Crash.log` and GLOBAL · ABOUT shows **LAST RESTART**. What the user sees is in [Features](features.md#watchdogs-and-the-crash-record). None of this is behind `DRUMBOY_PLUGINS`, so the `Stock` build has it too. The simulator build has no watchdogs.

## Known issues

- **Upstream, base 1.01 only:** `layerSong_resetAllBeats()` in `Controller.cpp` contains `(menu = LAYER_SONG_MENU)`, an assignment instead of a comparison, so clearing the selected track can switch the screen to the Layer Song menu. Upstream 1.11 has the comparison, so the bug is gone on `dev`. The generator avoids that function on both bases (Jira DRUMB-24).
- **Upstream:** samples at 48, 24, 16 and 8 kHz play about 8.8% slow (roughly 1.5 semitones flat), because the loader repeats or drops whole frames instead of resampling. 96 and 192 kHz files can alias.
- **Upstream:** the simulator reports several `sprintf` calls that write past the end of their buffers (`Controller.cpp`). On the device the extra bytes overwrite the next variable.
- The two items above were found on base 1.01 and have not been checked again on base 1.11.
- **Base 1.11, not checked on the hardware:** everything `dev` adds on top of the 1.01-cy.9 release. Not checked at all, even in the simulator: the Generator with the per-layer loop lengths and the SYNTH layers of 1.11. The Generator writes at most 64 beats per track, while stock 1.11 allows 128.

The task board is the Jira project DRUMB.
