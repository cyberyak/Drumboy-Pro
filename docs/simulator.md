# Simulator

The simulator runs the real application firmware on a Mac, with no device needed. You can play it in a window that shows the front panel, or run it headless from a script or a control socket to test changes before flashing. The firmware sources compile unchanged; only the hardware layer is replaced.

![Simulator window](images/simulator_panel.png)

- **Window:** the official panel drawing with the live LCD, LEDs and sound. Every key has a keyboard shortcut (printed in its corner), knobs turn by dragging or scrolling, **Cmd-R** power-cycles and **Cmd-L** opens the File menu's LOAD list, see [Keyboard](#keyboard).
- **Gamepad:** a connected controller plays the panel too, see [Gamepad](#gamepad).
- **Headless:** scripts press keys, turn knobs, take screenshots, record audio and check the firmware's state. `Simulator/tests/*.sim` are the functional tests.
- **AI assistants:** an MCP server lets a client such as Claude Code start the simulator, play it and see the screen, see [MCP server](#mcp-server).
- **Firmware problems:** it reports `sprintf` overflows, crashes and (optionally) stack overruns that would go unnoticed on the device.

Full reference (commands, options, internals): [Simulator/README.md](../02%20Software/Drumboy-Pro-App-H723/Simulator/README.md).

## Quick start

Requirements: macOS, Xcode command-line tools, CMake and Ninja. Install them with `brew install cmake ninja`, or let the scripts use the copies the STM32 VS Code extension bundles. The first build downloads SDL3.

```sh
cd "02 Software/Drumboy-Pro-App-H723"
cmake --preset Simulator
cmake --build --preset Simulator

# Once: a card image from the reference SD card contents in the repo (or your own card backup).
# The firmware wants a System/Firmware folder; it is empty, so git doesn't keep it.
mkdir -p "../Sd Card/System/Firmware"
Simulator/tools/make_card_image.sh "../Sd Card" ~/Library/Application\ Support/DrumboySim/drumboy.img

# Play it
Simulator/tools/run_sim.sh
```

The simulator is an x86_64 binary because the firmware keeps hardware addresses below 4 GB. On Apple silicon it runs under Rosetta.

The simulator has no watchdogs and writes no crash record: a firmware hang shows as a simulator that stops answering. The [watchdogs](features.md#watchdogs-and-the-crash-record) exist only in the device build.

## Card images

Card images live outside the repo, so all checkouts share them. Default folder: `~/Library/Application Support/DrumboySim`.

| Variable | Default | Used for |
|---|---|---|
| `DRUMBOY_SIM_DATA` | `~/Library/Application Support/DrumboySim` | Folder for the two images below |
| `DRUMBOY_SIM_CARD` | `$DRUMBOY_SIM_DATA/drumboy.img` | The card you play with |
| `DRUMBOY_SIM_TEST_CARD` | `$DRUMBOY_SIM_DATA/test.img` | The card the tests run on |
| `DRUMBOY_SD_BACKUP` | none | SD card folder used to create the test card if it's missing |

Add `--card-copy` to `run_sim.sh` to start from a fresh copy, so nothing the firmware saves stays on the image.

The card has to fit the firmware. On base 1.11 the firmware reads `System/Image/*.bmp`, which the reference `../Sd Card` folder has. It also checks at start-up that the folders `System/File`, `System/Drumkit`, `System/Image`, `System/Firmware` and `System/Preset` exist. A real card has them all, but the reference folder in a fresh checkout has no `System/Firmware` (git keeps no empty folders), and an image made without it stops the boot at `FWARE FOLDER ERROR`: hence the `mkdir` line above. An image made from a 1.01 card has only the old `.rwi` files and stops the boot at `SYSTEM FILE ERROR`: make a new image, or copy the `.bmp` files into it first (see [Moving to base 1.11](getting-started.md#moving-to-base-111)). The firmware also converts the 1.01 Files and drumkits on the image at the first start, as the device does.

## Keyboard

The shortcut of every key is printed in its corner. Three things work differently from the keys on the device, to make a keyboard easier to use. The firmware is the same.

| Keys | What happens |
|---|---|
| **Cmd-L** | Opens the File menu's LOAD list from any screen, on a slot that holds a project. It closes an open question or the manager first. Return (SELECT) twice then loads the project. |
| **Up / Down** in the LOAD list | Skip the empty slots and stop on the next slot that holds a project. A click on the panel's UP or DOWN key still steps one slot, as the device does. |
| **F** in the File menu | Ignored. On the device FILE pressed in the File menu opens the Plugin & Firmware Manager, which a second F by habit would do by accident. **Shift-F** opens the manager, and a click on the FILE key acts as the device does. With the manager open, F closes it as usual. |
| **Cmd-R**, **Cmd-Q** | Power cycle (needed after switching plugins in the manager); quit. |

## Gamepad

The first supported controller is the Sony DualSense (PS5), over Bluetooth or USB. Other controllers SDL3 knows (DualShock, Xbox, Switch Pro, 8BitDo …) work with the same mapping. Connect it before or after the simulator starts. Keyboard and mouse keep working beside it, and the window title shows the controller and the layer, for example `DualSense: Main`.

Buttons are named by position, with the DualSense name in brackets.

| DualSense | Main (no shoulder button) | Left (L1 held) | Right (R1 held) | Both (L1 + R1 held) |
|---|---|---|---|---|
| D-pad left, up, right, down | LEFT, UP, RIGHT, DOWN | Pads 1, 2, 3, 4 | FILE, DRUMKIT, MIXER, RHYTHM | EQ, EFFECT 1, EFFECT 2, REVERB |
| Left (Square), Top (Triangle), Right (Circle), Bottom (Cross) | PLAY/STOP, REC, GLOBAL, SELECT | Pads 7, 8, 9, 10 | METRONOME, IO, FILTER 1, FILTER 2 | LFO, LAYER INST, LAYER SONG, KNOB |
| Create, Options | CLEAR, STYLE | Pads 5, 6 | as Main | as Left |
| L2, R2 (triggers) | MUTE, FILL | the same | the same | the same |
| L3, R3 (stick clicks) | COPY, PASTE | as Main | SONG, RESET | as Right |
| Touchpad click, mic button | SONG, RESET | the same | the same | the same |
| Left stick ↔, ↕; right stick ↔, ↕ | Knobs 1, 2; 3, 4 | Knobs 5, 6; 7, 8 | as Main | as Left |

Hold L1 for the ten pads, R1 or both for the page keys. Sticks nudge the knobs, faster the further they tilt, and the value stays when the stick is let go. Changing layer never presses or turns anything: a button or stick keeps its job until it is released.

To change the mapping, put the lines that differ into `~/Library/Application Support/DrumboySim/gamepad.txt` (or pass `--gamepad-map FILE`), for example `north = PLAYSTOP`. `DrumboySim --print-gamepad-map` prints the built-in mapping to start from. Syntax and details: [Simulator/README.md](../02%20Software/Drumboy-Pro-App-H723/Simulator/README.md#gamepad).

## MCP server

`Simulator/tools/mcp/drumboy_sim_mcp.py` is an [MCP](https://modelcontextprotocol.io) server: an AI assistant (Claude Code or any other MCP client) can start the simulator, press keys, turn knobs, load a project, record the audio and see the 960×540 screen as a picture, with ordinary tool calls. It is one Python file with no dependencies and runs on the Python that ships with macOS.

Register it in Claude Code once, from the firmware folder (`02 Software/Drumboy-Pro-App-H723`), after building the simulator:

```sh
claude mcp add --scope user drumboy-sim -- python3 "$PWD/Simulator/tools/mcp/drumboy_sim_mcp.py"
```

`--scope user` makes it available in every project; leave it out to have it in this project only. `claude mcp remove drumboy-sim` takes it out again.

By default the simulator then runs hidden and silent, on a throwaway copy of the playing card, so nothing it saves reaches your image. The 15 tools (`start`, `screen`, `press`, `turn`, `load_project`, `play`, `record`, `stop` and others), the options, the limits and the server's own tests are in [Simulator/tools/mcp/README.md](../02%20Software/Drumboy-Pro-App-H723/Simulator/tools/mcp/README.md).

## Tests

```sh
Simulator/tools/run_tests.sh      # every Simulator/tests/*.sim, prints PASS/FAIL
```

| Test | Checks |
|---|---|
| `smoke` | Boot, main page, Rhythm page, transport and audio |
| `kit_pattern` | Loads a drumkit, plays pads with sound, records a pattern live |
| `plugin_manager` | Opens the manager, switches plugins, saves `plugins.txt` |
| `generator_pages` | Opens the generator, generates, visits GRIDS, EUCLID and STEP, plays the result |
| `gamepad` | Gamepad mapping without a controller: layers and their names, transport, sticks on a knob, pads with sound, rebinding |

Each test runs on a throwaway copy of the test card. Logs, screenshots and recordings go to `build/Simulator/test-output/<test>/`. The test card needs the 1.11 system images too: without `System/Image/*.bmp` every test times out at `wait-ready`.

The MCP server has its own tests, which start the server and speak the protocol to it:

```sh
python3 Simulator/tools/mcp/test_mcp.py --quick                  # 12 protocol tests, no card needed
python3 Simulator/tools/mcp/test_mcp.py --card /path/card.img    # all of them (43 with --old-card as well), about 2 minutes
```

## Screenshots for these docs

```sh
Simulator/tools/docs_screenshots.sh      # writes docs/images/*.png
```

It works on a throwaway copy of your playing card. It switches the CPU meter on, then runs `Simulator/tools/docs_screenshots.sim` (headless) and `docs_panel.sim`, which briefly opens the window for `simulator_panel.png`. Run it again whenever a screen in the docs changes.

Take them on an idle Mac: the CPU meter measures real time, so on a busy machine its line turns red in the pictures. On base 1.11 the RHYTHM key opens upstream's rhythm page, so `home_playing.png` and the window picture show that page instead of the step grid.
