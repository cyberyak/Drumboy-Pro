# MCP server for the Drumboy Pro simulator

`drumboy_sim_mcp.py` lets an AI assistant (Claude Code or any other MCP client) start the
simulator, press its keys, turn its knobs, load a project, listen to the audio and see the
960x540 screen as a picture in the chat, with ordinary tool calls.

It is one Python file with no dependencies. It runs on the Python that ships with macOS
(`/usr/bin/python3`, 3.9) and on newer ones. Nothing to install or download.

The server talks MCP over stdin/stdout and drives `DrumboySim` through its control socket
(see "Interactive" and "Commands" in [../../README.md](../../README.md)).

## What you need

- A built simulator: `build/Simulator/Simulator/DrumboySim` in the firmware folder
  (see [../../README.md](../../README.md)), or another binary named with `DRUMBOY_SIM_BIN`.
- An SD card image for the same firmware version. By default the server takes
  `~/Library/Application Support/DrumboySim/drumboy.img`.

## Register it in Claude Code

Run this once, in the firmware folder (`02 Software/Drumboy-Pro-App-H723`):

```bash
claude mcp add --scope user drumboy-sim -- python3 "$PWD/Simulator/tools/mcp/drumboy_sim_mcp.py"
```

`--scope user` makes the server available in every project. Leave it out to have it in this
project only. To use another card or binary, add `-e DRUMBOY_SIM_CARD=/path/card.img` or
`-e DRUMBOY_SIM_BIN=/path/DrumboySim` before the `--`.

To remove it again:

```bash
claude mcp remove drumboy-sim
```

A one-off try without changing any settings: put this in a file and start
`claude --mcp-config that-file.json --strict-mcp-config`.

```json
{"mcpServers": {"drumboy-sim": {"command": "python3",
  "args": ["/full/path/to/Simulator/tools/mcp/drumboy_sim_mcp.py"]}}}
```

## Tools

| Tool | What it does |
| --- | --- |
| `start` | Starts the simulator and waits for the boot (5 to 20 s). Returns the state and a picture of the screen. |
| `stop` | Stops the simulator and removes its temporary files. |
| `restart` | Reboots the firmware in the same process, like a power cycle. |
| `status` | Says whether a simulator is running, on which card, and shows the end of its log. |
| `screen` | The screen as a PNG image, plus the menu name. `panel: true` gives the whole panel (needs a window). |
| `press` | Presses a key or a chord (`MUTE+LAYER_3`), with optional hold time and repeat count. |
| `turn` | Turns one of the eight knobs by a number of clicks. |
| `sequence` | Sends a list of raw socket commands and returns each reply. |
| `state` | The firmware state as JSON, or one field of it. |
| `warnings` | Warnings the simulator has collected since boot. |
| `load_project` | Loads the project in a FILE slot (1 to 100) the way a player does, and can start playback. |
| `play` | Starts the sequencer and reports the audio level in dBFS. |
| `stop_playback` | Stops the sequencer and waits until it has stopped. |
| `record` | Records the audio output to a WAV file and reports peak and RMS. |
| `gamepad` | Passes a command to the simulator's game controller support. |

`press`, `turn`, `sequence`, `play` and `gamepad` take `screenshot: true` to return the screen
with the result. Each tool carries a full description that the assistant reads, so it needs no
other manual.

A typical session: `start`, `load_project` with `slot: 11` and `play: true`, `screen`,
`press` or `turn`, `record`, `stop`.

## What it will and will not do

- By default the simulator runs hidden and silent: no window, no sound from the speakers.
  Audio is still produced and can be measured (`play`, `record`). `start` with `window: true`
  opens the panel window and plays sound.
- By default the firmware works on a throwaway copy of the card image (`--card-copy`), so
  nothing it saves reaches your image. `keep_changes: true` runs on the image itself.
- `keep_changes` is refused for any image in `~/Library/Application Support/DrumboySim`
  (and in `$DRUMBOY_SIM_DATA`) unless `confirm_owner_card: true` is given as well.
- A card for another firmware version (for example a 1.01 card on firmware 1.11, which has no
  `System/Image/*.bmp`) stops the boot at "SYSTEM FILE ERROR". `start` notices this after about
  12 s, says so in plain words and shows the screen, instead of waiting for the timeout.
- One simulator at a time. The server stops it on `stop`, when the client closes stdin, on
  SIGTERM, SIGINT and SIGHUP, and on its own exit. A small helper process stops it even if the
  server is killed outright. Only the process the server started is ever stopped, by its pid.
- A reply from the simulator that starts with `error` comes back as a tool error with the
  simulator's own words.
- `sequence` refuses `quit` and `restart` (use the tools) and absolute paths for `screenshot`
  and `record`.

## Environment

| Variable | Meaning |
| --- | --- |
| `DRUMBOY_SIM_BIN` | Simulator binary. Default: `build/Simulator/Simulator/DrumboySim` in the firmware folder. |
| `DRUMBOY_SIM_CARD` | Default card image. |
| `DRUMBOY_SIM_DATA` | Folder of card images. Default: `~/Library/Application Support/DrumboySim`. |
| `DRUMBOY_SIM_MCP_OUT` | Folder for recordings without `save_to`. Default: `drumboy-sim-mcp` in the system temporary folder. |
| `DRUMBOY_SIM_MCP_LOG` | Also append the server log to this file. It always goes to stderr. |

## Tests

`test_mcp.py` starts the server as a child process and speaks the protocol to it. It runs
hidden and silent and closes everything it starts.

```bash
python3 test_mcp.py --quick
```

runs the 12 protocol tests (no card needed, about 15 s).

```bash
python3 test_mcp.py --card /path/card-1.11.img --old-card /path/card-1.01.img
```

runs all 43 (about 2 minutes): boot, screenshot, keys, knobs, load and play, record, restart,
stop, and that no simulator is left behind after `stop`, after the client goes away and after
the server is killed. The card is never written to: the simulator runs on copies. `--slot`
names a slot that holds a project (default 11), `--empty-slot` one that does not (default 99).
Without `--old-card` one test is skipped. The last line reads
`43 passed, 0 failed, 0 skipped, 43 in total`.

## Limits

- The control socket does not report the firmware version. `start` returns the version read
  from the source tree next to the server (`firmware_source_tree`), which is right only if the
  binary was built from it. The running version is printed in the top right corner of the screen.
- `load_project` reads the slot number from the picture of the FILE page. That reading is tied
  to the 1.11 screen layout. If it cannot read the number it falls back to counting key presses.
- The `gamepad` tool passes commands through unchanged. The simulator's game controller support
  is new and its commands may change.
- Tested on macOS only, with the simulator build described in the simulator README.
