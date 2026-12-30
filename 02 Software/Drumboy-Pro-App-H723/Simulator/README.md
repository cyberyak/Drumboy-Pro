# Drumboy Pro simulator

Runs the real firmware on macOS so changes can be checked without flashing: as a visual panel you play with keyboard, mouse or a gamepad, or headless, driven by a script or a socket (by you or an AI assistant). Each run boots the firmware, then presses keys, turns encoders, takes screenshots, records audio and checks state. Jira epic DRUMB-29; MIDI comes later.

## Build

Needs CMake and Ninja: on PATH (`brew install cmake ninja`), or the copies the STM32 VS Code extension bundles under `~/Library/Application Support/stm32cube/bundles/`. `run_sim.sh` finds both bundles by itself; with a plain `cmake` the preset's toolchain file (`Simulator/cmake/host.cmake`) finds the bundled Ninja. The first build fetches SDL3.

```sh
cmake --preset Simulator
cmake --build --preset Simulator          # -> build/Simulator/Simulator/DrumboySim

# SD card image from a folder with the card contents (once)
Simulator/tools/make_card_image.sh <SD card folder> ~/Library/Application\ Support/DrumboySim/drumboy.img
```

## Card images

The images live outside the repo, so every checkout and worktree shares them. Defaults and overrides (`Simulator/tools/sim_env.sh`):

| Variable | Default | Used for |
|---|---|---|
| `DRUMBOY_SIM_DATA` | `~/Library/Application Support/DrumboySim` | Folder for the two images below |
| `DRUMBOY_SIM_CARD` | `$DRUMBOY_SIM_DATA/drumboy.img` | Card you play with (`run_sim.sh`; `DrumboySim` uses it when `--card` is not given) |
| `DRUMBOY_SIM_TEST_CARD` | `$DRUMBOY_SIM_DATA/test.img` | Card the tests run on (`run_tests.sh`) |
| `DRUMBOY_SD_BACKUP` | none | Folder with SD card contents, copied onto the test card when it does not exist yet |

A card image given as the first argument of `run_sim.sh` / `run_tests.sh`, or `--card` for `DrumboySim`, wins over the variables. A missing image stops the script with a message saying how to make one.

## Window

```sh
Simulator/tools/run_sim.sh                # builds if needed, opens the panel on the playing card
Simulator/tools/run_sim.sh other.img      # on another card image
Simulator/tools/run_sim.sh --card-copy    # same, but changes don't stay on the card image
```

The window shows the official panel drawing (`01 Hardware/Drawing/Drumboy Pro Graphic.ai`, rendered at the window's resolution) with the live LCD. Sound plays through the Mac's default output.

- **Keys:** the Mac shortcut is printed in each key's bottom-right corner; clicking works too. A pressed key is highlighted, including presses from scripts and `simctl`.

  | Keys | Shortcuts |
  |---|---|
  | RESET, PLAY/STOP, REC | delete, space, R |
  | SELECT, UP, CLEAR / LEFT, GLOBAL, RIGHT / COPY, DOWN, PASTE | return, ↑, X / ←, esc, → / C, ↓, V |
  | MUTE, FILL, STYLE; SONG (bottom left) | Q, W, E; tab |
  | FILE, DRUMKIT, MIXER | F, D, M |
  | RHYTHM, METRONOME, IO / FILTER 1, FILTER 2, EQ / EFFECT 1, EFFECT 2, REVERB | T, N, O / H, J, G / Y, U, B |
  | LFO, LAYER INST, LAYER SONG; KNOB (bottom right) | L, I, S; K |
  | Pads 1–10 | 1 … 9, 0 |

- **Knobs:** drag left/right (or up/down), two-finger scroll over a knob, or hold ⌥ Option over a knob and move the pointer (the pointer stays put while Option is held). Knobs are numbered 1–8 (top row 1–4); `turn` uses 0–7.
- **LEDs:** pads light from the firmware's pad LED expander (a voice playing), the side meters from the EQ LED expanders.
- **Power cycle:** ⌘R (needed after switching plugins in the manager). **Quit:** ⌘Q or close the window.
- **LOAD list:** ⌘L opens the File menu's LOAD list from any screen, on a slot that holds a project. It closes an open question or the manager, enters the File menu afresh, steps to LOAD and on to the next slot with a project; return (SELECT) twice then loads it. In the LOAD list the ↑ / ↓ keys skip the empty slots (SELECT on an empty slot does nothing and says nothing). A click on the panel's UP / DOWN key still steps one slot, as the device does.
- **F in the File menu:** on the device FILE pressed in the File menu opens the plugin manager, which then takes every key. From the keyboard a plain F is ignored there, so a second F by habit does not land in the manager; **⇧F** (Shift-F) opens it, and a click on the FILE key acts as the device does. With the manager open, F closes it as before.

SONG and KNOB are assigned to the bottom-left and bottom-right keys by keypad wiring; swap them in `src/sim_window.cpp` if the device disagrees.

## Gamepad

The first supported controller is the Sony DualSense (PS5), over Bluetooth or USB, and the built-in mapping is laid out for it. Any other controller SDL3 knows (DualShock, Xbox, Switch Pro, 8BitDo …) works with the same mapping, because buttons are taken by position. Connect it before or after the simulator starts. The window title shows the controller and the layer, for example `Drumboy Pro Simulator - DualSense: Main`, and losing the controller releases whatever it held. Keyboard and mouse keep working beside it. The window does not need to be in front.

Buttons are named by position, with the DualSense name in brackets. On an Xbox pad Bottom, Right, Left, Top are A, B, X, Y, L1 / R1 are LB / RB, and Create / Options are View / Menu.

| DualSense | Main (no shoulder button) | Left (L1 held) | Right (R1 held) | Both (L1 + R1 held) |
|---|---|---|---|---|
| D-pad left, up, right, down | LEFT, UP, RIGHT, DOWN | Pads 1, 2, 3, 4 | FILE, DRUMKIT, MIXER, RHYTHM | EQ, EFFECT 1, EFFECT 2, REVERB |
| Left (Square), Top (Triangle), Right (Circle), Bottom (Cross) | PLAY/STOP, REC, GLOBAL, SELECT | Pads 7, 8, 9, 10 | METRONOME, IO, FILTER 1, FILTER 2 | LFO, LAYER INST, LAYER SONG, KNOB |
| Create, Options | CLEAR, STYLE | Pads 5, 6 | as Main | as Left |
| L2, R2 (triggers) | MUTE, FILL | the same | the same | the same |
| L3, R3 (stick clicks) | COPY, PASTE | as Main | SONG, RESET | as Right |
| Touchpad click, mic button | SONG, RESET | the same | the same | the same |
| Left stick ↔, ↕; right stick ↔, ↕ | Knobs 1, 2; 3, 4 | Knobs 5, 6; 7, 8 | as Main | as Left |

- **Layers:** the two shoulder buttons pick the layer: none is Main, L1 is Left (the pads), R1 is Right (page keys), both is Both (more page keys). The shoulder buttons do nothing else.
- **Changing layer never presses or turns anything.** A button keeps its key until that button is released, and a pushed stick keeps its knob until it is back in the middle, whatever happens to L1 and R1 meanwhile.
- **Chords** work as on the panel: hold L2 (MUTE), then L1 + D-pad up mutes pad 2.
- **Sticks nudge:** pushing turns the knob, further is faster (up to 30 detents a second, and the firmware accelerates fast turns as it does on the device). Letting go leaves the value where it is. Right and up turn clockwise. Only the stronger axis of a stick turns, so a sideways push does not move the other knob. The first 12% of travel does nothing.
- **Not mapped:** the PS button, back paddles, and the panel's function button (test mode). Two keys that share a gamepad button (UP and pad 2, say) cannot be held together from the pad. macOS can keep the PS and Create buttons for itself (Launchpad, screen capture); if Create does not arrive, give CLEAR and pad 5 another button in the mapping file.

### Changing the mapping

The mapping is a text file read at start: `--gamepad-map FILE`, or else `gamepad.txt` in `$DRUMBOY_SIM_DATA` (`~/Library/Application Support/DrumboySim/gamepad.txt`) if it exists. It is applied on top of the built-in mapping, so it only needs the lines that differ. `DrumboySim --print-gamepad-map` prints the built-in mapping with every input name, as a file to start from.

```
# gamepad.txt
north    = PLAYSTOP          # a button presses a panel key (names as `keys` lists them)
lb+north = MUTE+LAYER_7      # with L1 held: several keys at once
lx       = knob 1 -10        # stick axis: knob 1-8, then detents per second (negative reverses)
start    = none              # switch a binding off
deadzone = 0.2               # stick travel that is ignored, 0-1 (default 0.12)
trigger  = 0.5               # L2 / R2 travel that counts as pressed (default 0.5)
rate     = 30                # knob rate for bindings without their own (default 30)
```

`clear` on a line of its own drops every binding above it, for a mapping written from scratch. Buttons before the last `+` have to be held first; of the bindings that fit, the one with the most held buttons wins. A line that does not parse is reported on stderr with its line number and skipped.

To try a line without restarting: `simctl --socket sim.sock "gamepad bind north = PLAYSTOP"`, and `gamepad reset` or `gamepad load FILE` to go back. `gamepad map` shows what is in force.

## Test

```sh
DRUMBOY_SD_BACKUP=<SD card folder> Simulator/tools/run_tests.sh   # first run: creates the test card
Simulator/tools/run_tests.sh              # every Simulator/tests/*.sim, prints PASS/FAIL
Simulator/tools/run_tests.sh card.img Simulator/tests/smoke.sim   # one test on another card
```

Tests use their own card, `$DRUMBOY_SIM_TEST_CARD` (made from `$DRUMBOY_SD_BACKUP` on first run, so your playing card's plugins and files don't affect results), and each test runs on a throwaway clone of it (`--card-copy`). Since stock V1.11 the card must hold the new system images (`System/Image/*.bmp` from `02 Software/Sd Card`): without them the firmware stops at the SD card alert and every test times out at `wait-ready`. The log, screenshots and WAVs go to `build/Simulator/test-output/<test>/`.

### MCP server

`tools/mcp/drumboy_sim_mcp.py` wraps the control socket as an MCP server, so an AI assistant (Claude Code or any other MCP client) can start the simulator, play it and see the screen with tool calls. How to register it, its tools and its own tests (`test_mcp.py`, 12 quick ones without a card, 43 in all): [tools/mcp/README.md](tools/mcp/README.md).

### Interactive (step by step, e.g. from an AI session)

```sh
cd build/Simulator && Simulator/DrumboySim --card ~/Library/Application\ Support/DrumboySim/drumboy.img --card-copy \
    --delay-scale 0.2 --control sim.sock --out . &
../../Simulator/tools/simctl --socket sim.sock wait-ready "press RHYTHM" "screenshot rhythm.png" state
../../Simulator/tools/simctl --socket sim.sock quit
```

Socket paths are limited to 103 characters, so a relative path is easiest.

### Commands

One per line in a script, or one per argument to `simctl`. Each command replies `ok …` or `error …`, and a script stops at the first error (exit code 1).

| Command | |
|---|---|
| `press KEY[+KEY…] [hold_ms]` | Press and release; `+` holds keys together (`press MUTE+3`) |
| `down KEY` / `up KEY` | Hold / release |
| `keys` | Key names: RESET PLAYSTOP(PLAY) REC ADD UP CLEAR LEFT CENTER RIGHT COPY DOWN PASTE MUTE FILL STYLE SONG FILE DRUMKIT MIXER RHYTHM METRONOME IO FILTER_0 FILTER_1 EQ EFFECT_0 EFFECT_1 REVERB LFO LAYER_INST LAYER_SONG KNOB, pads LAYER_0…LAYER_9 (or 0…9) |
| `turn ENC DETENTS` | Encoder 0–7, negative = counter-clockwise; decoded by the firmware's own quadrature filter |
| `button` | Function button (test mode) |
| `load-skip up\|down` | File menu, LOAD list: puts the slot pointer one short of the next slot that holds a project, so the `press UP` / `press DOWN` that follows lands on it. Replies `ok 1` when it moved, `ok 0` anywhere else or when no slot holds a project |
| `gamepad press BUTTON[+BUTTON…] [hold_ms]`, `gamepad down\|up BUTTON`, `gamepad axis lx\|ly\|rx\|ry\|lt\|rt VALUE` | Gamepad input through the mapping, no controller needed (`gamepad press rb+dpdown`); axis values are -1…1, triggers 0…1 |
| `gamepad status\|map\|buttons`, `gamepad bind LINE`, `gamepad load FILE`, `gamepad reset` | Connected pads, layer and held keys; the mapping in force; input names; change the mapping at run time |
| `gamepad plug` / `gamepad unplug` | With the window open: attach / remove a virtual controller, so the commands above go through SDL like a real one |
| `wait MS`, `wait-ready`, `wait-menu NAME`, `wait-stable [quiet_ms]` | Waits: fixed time, main loop reached, menu shown, screen unchanged for quiet_ms (the CPU / MEM meter box is left out) |
| `screenshot PATH` | LCD as PNG (960×540) |
| `window-screenshot PATH` | Whole panel window as PNG (with the window open) |
| `record PATH MS`, `level [MS]` | Audio output as WAV (44.1 kHz, int32 stereo); peak/RMS in dBFS |
| `state`, `get FIELD` | JSON: menu, play, record, tempo, layer, bank, alert, file.slot, file.slotFull, generator, manager, lcd.*, audio.*, leds, gamepad.pads, gamepad.keys, gamepad.layer |
| `dump-track N` | Raw beats of track N (1–10) in the current bank |
| `expect FIELD OP VALUE` | Assertion, OP is `== != < <= > >=` (`expect menu == RHYTHM`) |
| `warnings` | Firmware problems detected at run time (see below) |
| `restart` | Power cycle (re-exec on the same card, e.g. after switching plugins) |
| `quit [code]` | Exit |

Options: `--card IMAGE`, `--card-copy`, `--script FILE` (or `-` for stdin), `--control SOCKET`, `--out DIR`, `--run-ms N`, `--delay-scale F`, `--window` / `--headless`, `--gamepad-map FILE`, `--print-gamepad-map`. The window opens unless `--script` or `--run-ms` is given, and `--window` shows it while a script runs. A scale below 1 shortens `HAL_Delay`, mostly the boot animation (boot takes ~2.5 s at 0.2, ~9 s at 1).

### Firmware problems it reports

- **sprintf overflows:** the sim writes only the bytes that fit, as they land on the device. The extra bytes are dropped, so the screen matches the device. Each call site is reported once in `warnings` and on stderr.
- **Crashes:** the sim prints the signal, PC and load address. Symbolize with `atos -arch x86_64 -o DrumboySim -l LOAD PC`. Integer division by zero crashes here, but returns 0 on the Cortex-M7.
- **`-DDRUMBOY_SIM_STACK_CHECK=ON`:** builds the firmware with `-fstack-protector-all` to catch other stack overruns.

## How it works

The application (`Core/Library`, `Core/Plugin`, `main.cpp`), the CubeMX init files (`Core/Src`) and FatFs compile against the real ST headers. None of them change for the sim. Only the hardware layer is replaced:

| Device | Simulator |
|---|---|
| CMSIS core (`core_cm7.h`, intrinsics) | `hal/core_cm7.h`; interrupt masking in `src/sim_cpu.cpp` |
| HAL driver sources | `src/sim_hal.cpp` |
| SDRAM, RAM_D3, peripheral and core registers | memory mapped at the same addresses (`src/sim_memory.cpp`) |
| Interrupts | timer thread (`src/sim_timers.cpp`), audio clock, panel events. ISRs run under one interrupt lock that `__disable_irq` also takes |
| LCD (NT35516, 16-bit 8080 bus) | `SimReg32` GPIO proxies (`hal/stm32h7xx.h`) feed a bus decoder (`src/sim_gpio.cpp`, `src/sim_lcd.cpp`) |
| Keys, encoders, LEDs (6 × MCP23017, EXTI) | expander register model + EXTI (`src/sim_panel.cpp`); panel window with SDL3 (`src/sim_window.cpp`), gamepad mapping (`src/sim_gamepad.cpp`) |
| Audio (I2S DMA, SGTL5000) | 44.1 kHz thread calling the DMA half/full callbacks, 60 s history (`src/sim_audio.cpp`), SDL3 playback |
| SD card (`sd_diskio.c`) | FatFs on a raw card image (`src/sim_diskio.cpp`) |
| `main()` | compiled as `firmware_main()` and run on its own thread (`src/sim_main.cpp`) |

`hal/sim_prelude.h` is force-included into every source. It neutralises the MCU `section` attributes, gives FatFs a 32-bit `DWORD`, restores `__weak` and routes `sprintf` through the checked wrapper.

`Lcd.cpp` is compiled from a generated copy (`cmake/lcd_source.cmake`). Its pixel loops cache `volatile uint32_t* reg = &(port->BSRR)`, which would bypass the GPIO proxies, so the copy declares them `auto`.

**Why x86_64:** the firmware keeps MCU addresses in `uint32_t` (SDRAM `0xC0000000`, icons at `0x38000000`, `DWT_CYCCNT`). The simulator therefore maps memory at those exact addresses, below 4 GB. arm64 macOS reserves the whole low 4 GB, while an x86_64 binary linked with a small `__PAGEZERO` may use it. On Apple silicon it runs under Rosetta.

The firmware builds don't change: simulator code lives only in `Simulator/` and behind the `DRUMBOY_SIMULATOR` CMake option.
