# Documentation

Documentation for the cyberyak firmware for the Randomwaves Drumboy Pro. The [main README](../README.md) gives the short version.

The pages describe the `dev` branch, which is based on Randomwaves 1.11 (`1.11-cy.9`, not released and not checked on the hardware yet). Where the 1.01-cy.9 release differs, the page says so.

| Page | For | What's in it |
|---|---|---|
| [Getting started](getting-started.md) | Players | Install, update, moving to base 1.11, go back to stock, the SD card layout, switching plugins on, key names |
| [Features](features.md) | Players | A tour with screenshots: the pattern generator, Plugin & Firmware Manager, CPU meter, fixes, watchdogs and the crash record |
| [Simulator](simulator.md) | Players and developers | Run the firmware on a Mac, with a front panel window (keyboard, mouse, gamepad) or headless in scripted tests, or let an AI assistant drive it through the MCP server |
| [Development](development.md) | Developers | Building, presets and options, versioning, releasing, branches, memory budget, file format, known issues |
| [CHANGELOG](../CHANGELOG.md) | Everyone | What changed in each release |

Reference docs next to the code:

| Topic | Doc |
|---|---|
| Pattern generator (all four pages, file format) | [Generator.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/Generator.md) |
| Plugin & Firmware Manager, show mode | [Manager.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/Manager.md) |
| Writing a plugin (hooks, events, frames) | [Plugin development guide](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/README.md) |
| CPU Meter and Hook Monitor plugins | [CpuMeter.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/CpuMeter.md), [HookMonitor.md](../02%20Software/Drumboy-Pro-App-H723/Core/Plugin/HookMonitor.md) |
| Simulator internals and script commands | [Simulator/README.md](../02%20Software/Drumboy-Pro-App-H723/Simulator/README.md) |
| Simulator MCP server for AI assistants (registering, tools, tests) | [Simulator/tools/mcp/README.md](../02%20Software/Drumboy-Pro-App-H723/Simulator/tools/mcp/README.md) |
| Firmware files for the manager's Firmware page | [Sd Card/Firmware/README.md](../02%20Software/Sd%20Card/Firmware/README.md) |
| On-device controls of the generator and the manager | [Sd Card/Plugins/README.md](../02%20Software/Sd%20Card/Plugins/README.md) |
| Upstream's notes for V1.11 | [Release-Notes-V1.11.md](../02%20Software/Firmware/Release-Notes-V1.11.md) |

All screenshots in [images/](images/) come from the simulator running the real firmware. To take them again, run `Simulator/tools/docs_screenshots.sh` (see [Simulator](simulator.md#screenshots-for-these-docs)). The window picture `simulator_panel.png` is still from base 1.01, so it shows the old Rhythm menu and a help line without Cmd-L; the others are from base 1.11 (`dev`).
