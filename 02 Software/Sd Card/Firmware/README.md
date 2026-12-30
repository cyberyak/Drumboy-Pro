# Firmware library

Put Drumboy Pro update files (`Drumboy_Pro_Fw_*.bin`) in a `Firmware` folder on the SD card, for example:

```
Firmware/
  Drumboy_Pro_Fw_01_01.bin          ← stock Randomwaves 1.01
  Drumboy_Pro_Fw_01_01_cy03.bin     ← cyberyak 1.01-cy.3
```

Both come with every cyberyak release on GitHub.

The releases so far are built on stock 1.01. A build of the `dev` branch is based on stock 1.11 and its files are called `Drumboy_Pro_Fw_01_11.bin` (stock Randomwaves 1.11, in `02 Software/Firmware/` of the repository) and `Drumboy_Pro_Fw_01_11_cy09.bin` (cyberyak 1.11-cy.9, which you build yourself: it is not released yet and not checked on the hardware).

## Switching firmware on the device (cyberyak firmware only)

1. Press **FILE** to open the File menu, then press **FILE** again: the **Plugin & Firmware Manager** opens in the song lanes.
2. Press **LEFT** or **RIGHT** to switch to the **FIRMWARE** page.
3. Select a file with **UP/DOWN** (or knob 1) and press **GLOBAL** (the key between LEFT and RIGHT), then **GLOBAL** again to confirm.
4. The Drumboy checks the file (CRC), copies it to the SD root and restarts; the bootloader shows "UPDATING FIRMWARE" and installs it. The library copy stays here.

Stock firmware has no manager: to come back from stock, copy a cyberyak `Drumboy_Pro_Fw_*.bin` to the SD root yourself and power-cycle.

Switching between base 1.01 and base 1.11 is more than a firmware file. Firmware 1.11 converts the Files and drumkits on the card to a new format at its first start (the originals are kept in `System/Backup`) and reads its pictures from `System/Image/*.bmp`, while 1.01 reads `*.rwi` and cannot load the converted files. Read "Moving to base 1.11" in `docs/getting-started.md` of the [GitHub repository](https://github.com/cyberyak/Drumboy-Pro/blob/dev/docs/getting-started.md#moving-to-base-111) before you switch either way.

Do not use `System/Firmware/` for the library — the bootloader empties that folder on every update.
