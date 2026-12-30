# Getting started

The cyberyak firmware replaces the application firmware on your Drumboy Pro. It installs from the SD card like an official update, and you can go back to stock the same way. With every plugin switched off it behaves like stock, apart from the fork's [fixes](features.md#fixes) and a version label in the File menu.

This page covers two builds. The latest release is **1.01-cy.9**, on Randomwaves 1.01. The `dev` branch is on Randomwaves **1.11** and reports `1.11-cy.9`; it is not released, so you [build it](development.md#building) yourself, and it has not been checked on the hardware yet. Read [Moving to base 1.11](#moving-to-base-111) before you install it.

## Install

1. Download `Drumboy_Pro_Fw_01_01_cyNN.bin` from the latest [GitHub release](https://github.com/cyberyak/Drumboy-Pro/releases), or [build it](development.md#building). A build of `dev` is named `Drumboy_Pro_Fw_01_11_cy09.bin`.
2. Copy it to the **root** of the SD card. It must be the only firmware file there. On a Mac, use `cp -X` and delete any `._*` files.
3. Optional: copy the release's `plugins.txt` to `Plugins/plugins.txt` on the card. Without it, every plugin stays off.
4. Put the card back in and power-cycle. The bootloader shows `UPDATING FIRMWARE`, checks the CRC, flashes the firmware and moves the file to `System/Firmware/`.

To check what's running, open the File menu. The top-right corner shows `CYBERYAK 1.01-CY.9` for the release, or `CYBERYAK 1.11-CY.9` for a build of `dev` (as in the picture).

![File menu with the version label](images/file_menu.png)

> **Back up your SD card first.** Since 1.01-cy.7, File → SAVE appends generator data to your Files (`.rwf`). Stock firmware of the same base still loads them, but back up before trying a new build. A build on base 1.11 also converts every File and drumkit on the card at its first start: see [Moving to base 1.11](#moving-to-base-111).

## Go back to stock

Copy the official `Drumboy_Pro_Fw_01_01.bin` to the SD card root and power-cycle. It's attached to every release up to 1.01-cy.9. The official 1.11 file, `Drumboy_Pro_Fw_01_11.bin`, is in `02 Software/Firmware/` on `dev`. You can also switch firmware from the manager's [Firmware page](features.md#plugin--firmware-manager).

Notes:
- The bootloader only accepts file names up to 32 characters. It empties `System/Firmware/` on every update, so keep your firmware library in `Firmware/` instead.
- An SD-card update never changes the bootloader. Recovering a broken bootloader needs an ST-Link.
- Going back from base 1.11 to firmware older than V1.10 (official 1.01 or a `1.01-cy` build) takes two more steps, because the card has changed: see the end of [Moving to base 1.11](#moving-to-base-111).

## Moving to base 1.11

This applies to a build of the `dev` branch (`1.11-cy.9`), and to official firmware V1.10 or newer. None of it has been checked on the hardware with the cyberyak build yet, so keep a full copy of the card.

- **The card needs the new screen images.** Since V1.10 the firmware reads `System/Image/*.bmp`. A card made for 1.01 has only the old `.rwi` files there, and the device reports `SYSTEM FILE ERROR`. Copy the seven `.bmp` files from `02 Software/Sd Card/System/Image` into the card's `System/Image` folder before the first start. The old `.rwi` files can stay beside them: firmware 1.01 still needs them if you go back.
- **Files and drumkits are converted once.** They are now in file format 2. At the first start the firmware checks every slot (`[ CHECKING FILES ]`, `[ CHECKING DRUMKITS ]`), converts what was saved by 1.01 and shows `[ n FILES CONVERTED ]`. A copy of each old file goes to `System/Backup/File` or `System/Backup/Drumkit` under the same name. The Generator's data in a File is carried over.
- **Converted files do not load on firmware older than V1.10.** To go back, install the older firmware and copy the files from `System/Backup/File` and `System/Backup/Drumkit` back to `System/File` and `System/Drumkit`. Anything saved after the conversion stays in format 2 and is not in the backup.
- **The REV and EQ keys have changed places** in V1.11. On a unit with the old legends the key printed "EQ" opens REVERB and the key printed "REV" opens EQ.
- The rest of 1.11 (SAMPLE and SYNTH layers, LFOs, 128-beat banks, new FX screens) is described in upstream's notes, [`Release-Notes-V1.11.md`](../02%20Software/Firmware/Release-Notes-V1.11.md). What the fork changes on this base is in the [changelog](../CHANGELOG.md).

## SD card layout

The cyberyak firmware adds two folders next to the stock ones:

```
Plugins/
  plugins.txt           which plugins run ("id = on|off"), rewritten by the manager
  README.md             on-device controls
Firmware/
  Drumboy_Pro_Fw_01_01.bin          stock, for the manager's Firmware page
  Drumboy_Pro_Fw_01_01_cy09.bin     cyberyak builds
  Drumboy_Pro_Fw_01_11.bin          stock 1.11
  Drumboy_Pro_Fw_01_11_cy09.bin     a build of dev (base 1.11)
  README.md
```

`plugins.txt`:

```
cpu_meter = off        # Audio and main-loop CPU load (green line, top-left)
hook_monitor = off     # Developer view of step/note/key/encoder/MIDI events (cyan line)
```

Changes apply after a restart. A missing file, or a plugin that isn't listed, means off. A line for a plugin the firmware does not have (for example `psychedelic`, removed on base 1.11) is ignored. The easiest way to switch plugins is the [manager](features.md#plugin--firmware-manager), which rewrites this file for you. The pattern generator and the manager are part of the firmware and always available.

On base 1.11 the firmware also writes two things under `System/` by itself: the `System/Backup` folder (old-format copies from the conversion, and a working file while a save is in progress) and `System/Crash.log`, one line per [crash restart](features.md#watchdogs-and-the-crash-record).

## Key names

The code uses internal names for keys, but two keys have different names printed on the device. The docs use the **printed** names.

| Printed on the device | In the code (left keypad index) |
|---|---|
| SELECT (left of UP) | `ADD` (3) |
| GLOBAL (between LEFT and RIGHT) | `CENTER` (7) |

Other left-keypad indices: RESET 0, PLAY/STOP 1, REC 2, UP 4, CLEAR 5, LEFT 6, RIGHT 8, COPY 9, DOWN 10, PASTE 11, MUTE 12, FILL 13, STYLE 14, SONG 15. FILE is index 0 on the right keypad.

## Quick reference

| To | Press |
|---|---|
| Open the pattern generator | Hold **FILL** + press **STYLE** |
| Next generator page (GEN → GRIDS → EUCLID → STEP) | **STYLE** |
| Close the generator | **FILL + STYLE** or **FILE** |
| Open the Plugin & Firmware Manager | **FILE**, then **FILE** again |
| Switch a plugin on/off (then restart) | Manager → **GLOBAL** |
