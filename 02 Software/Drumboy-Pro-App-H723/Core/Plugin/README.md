# Plugin development guide

Plugins are native C++ classes compiled into the firmware. They are registered at boot, switched on per SD card (`Plugins/plugins.txt`), and run from the main loop — never inside an interrupt. Everything here is built only with `DRUMBOY_PLUGINS` (on in all presets except `Stock`).

User-facing overview: [Features](../../../../docs/features.md); all docs: [docs/README.md](../../../../docs/README.md).

## Files in this folder

| File | What it is | Docs |
|---|---|---|
| `Plugin.h` | Plugin interface, show-canvas constants, host API | this page |
| `PluginHost.cpp` | Event queue, config, dispatch, frames, messages, audio tap | this page |
| `BuiltinPlugins.cpp` | Registration list | this page |
| `CpuMeter.cpp` | `cpu_meter` | [CpuMeter.md](CpuMeter.md) |
| `HookMonitor.cpp` | `hook_monitor` | [HookMonitor.md](HookMonitor.md) |
| `Manager.cpp/.h` | Plugin & Firmware Manager, show mode | [Manager.md](Manager.md) |
| `Generator.cpp/.h` | Pattern generator page, file block | [Generator.md](Generator.md) |
| `PatternGen.cpp/.h` | Pattern engine (pure logic, host-testable) | [Generator.md](Generator.md#engine-patterngen) |

Hook macros live in `Core/Library/Global/PluginHooks.h`; the profiler used by the CPU meter in `Core/Library/Global/Profiler.*`.

## How it fits together

```
 interrupts (audio, play timer, MIDI, keys)          main loop
 ─────────────────────────────────────────          ─────────────────────────────────────────
 PLUGIN_EVENT / PLUGIN_KEYPAD ──► queue (128) ──►  pluginHost_update()
                                                      1. up to 32 events:
                                                         generator → manager → every running plugin's onEvent()
                                                      2. every 33 ms (~30 fps):
                                                         save LCD state
                                                         generator page frame  OR  every plugin's onFrame() + message line
                                                         manager / show-mode frame
                                                         restore LCD state
```

- The queue is interrupt-safe; when it is full, new events are counted as dropped (`pluginHost_getDroppedEvents()`).
- The generator and manager are pages, not `Plugin`s: they see events first and swallow the keys and knobs they use.
- The host saves and restores the LCD font, spacing, alignment and colours around frames, so a plugin may change them freely.
- A plugin that is not switched on (or whose `onStart()` returned false) gets no calls at all.

## The interface

```cpp
class Plugin {
   public:
    virtual const char* id() const = 0;                 // Key in plugins.txt, e.g. "cpu_meter"
    virtual const char* name() const = 0;               // Shown in the manager
    virtual const char* kind() const;                   // "BUILT-IN" (manager column)

    virtual bool onStart();                             // Once at boot when enabled; false = stays off
    virtual bool isActive() const;                      // Return false after a runtime failure
    virtual void onEvent(const PluginEvent& event);     // Once per queued event
    virtual void onFrame(Lcd& lcd);                     // ~30 fps

    // Show mode (see Manager.md#show-mode)
    virtual bool canShow() const;                       // true = manager offers SELECT = SHOW
    virtual void onShowStart();
    virtual void onShowFrame(Lcd& lcd);                 // Instead of onFrame while showing
    virtual void onShowEnd();
};
```

## Events

`PluginEvent { type, a, b, c, tick }` — `tick` is `HAL_GetTick()` when the event was pushed.

| Type | a | b | c | Pushed from |
|---|---|---|---|---|
| `PLUGIN_EVENT_STEP` | step (16th) low byte | step high byte | – | play timer, each 16th |
| `PLUGIN_EVENT_NOTE` | layer 0-9 | velocity 0-127 | – | each triggered beat |
| `PLUGIN_EVENT_KEY` | keypad (0 layer, 1 left, 2 right) | key index | 1 press / 0 release | keypad scan |
| `PLUGIN_EVENT_ENCODER` | encoder 0-7 | delta (`int8_t`, ±1) | – | encoder scan |
| `PLUGIN_EVENT_MIDI_IN` | byte (clock / active sensing filtered) | – | – | UART RX |
| `PLUGIN_EVENT_MIDI_OUT` | status | data 1 | data 2 | MIDI send (clock filtered) |

Key indices: see [Getting started → Key names](../../../../docs/getting-started.md#key-names).

## Hooks into the stock firmware

All are macros in `PluginHooks.h` that compile to nothing (or to a constant) in the `Stock` build.

| Macro | Where | Purpose |
|---|---|---|
| `PLUGIN_INIT(controller)` | `main.cpp`, after `controller.initialize()` | Register, read `plugins.txt`, start plugins |
| `PLUGIN_UPDATE(controller)` | main loop | Events and frames |
| `PLUGIN_EVENT(type, a, b, c)` | Controller | Push an event |
| `PLUGIN_KEYPAD(keypad, states, count)` | Controller | Push key press/release events |
| `PLUGIN_INPUT_CAPTURED()` | Controller key/encoder dispatch | A page owns key **presses** and knobs (releases still pass, so held modifiers don't stick) |
| `PLUGIN_SCREEN_CAPTURED()` | `lcd_update()` call | Manager/show mode own the lane area; stock redraws pause |
| `PLUGIN_KEY_PASSES(keypad, key)` | capture filter | Keys still allowed through (PLAY/STOP and RESET in the generator) |
| `PLUGIN_AUDIO_TAP(buffer, frames)` | I2S callbacks | Level/bass/treble peaks (~200 flops per block) |
| `PLUGIN_BEAT_GATE(layer, bank, beat, start, micro, volume)` | play timer, before a beat plays (micro = fill/ratchet repeat index) | Trig condition, probability roll and velocity, decided once per beat |
| `PLUGIN_BEAT_COLOR(lcd, layer, bank, beat, start)` | `lcd_drawBeat` | Generated steps: tick colour by probability |
| `PLUGIN_FILE_SAVE(file)` | `sd_saveFile`, after `EOF` | Append the CYBX block; `false` fails the save |
| `PLUGIN_FILE_LOADED(file, path, ok)` | `sd_loadFile` | Read the CYBX block |
| `PLUGIN_PROJECT_RESET()` | `resetProjectState` (File → NEW, CLEAR of the loaded slot) | Drop the plugin data of the blanked project |

Adding a hook: add the macro in both branches of `PluginHooks.h`, call it from the stock code, then rebuild the `Stock` preset and check the binary is still identical to a `Stock` build made before your change. (On base 1.01 that build was byte-identical to the official firmware. On base 1.11 it also carries the fork's I2C fixes, watchdogs and crash record, which are not behind `DRUMBOY_PLUGINS`, so compare two `Stock` builds instead.)

## Host API (`Plugin.h`)

| Function | Use |
|---|---|
| `pluginHost_getAudio()` | `{level, bass, treble}` peaks 0..1 since the last frame |
| `pluginHost_message(text, error)` | One-line message in the top strip (6 s, errors red for 15 s) |
| `pluginHost_getDroppedEvents()` | Queue overflow counter |
| `kShowX/kShowY/kShowWidth/kShowHeight` | Show canvas: 20, 131, 920×310 |
| `Lcd::beginStream(x0,y0,x1,y1)` / `streamPixel(c)` / `endStream()` | Fast pixel streaming into a rectangle |

Plugins that need the Controller's internals use `struct PluginAccess` (declared a `friend` of `Controller`); see `Generator.cpp`. Keep such access in one place.

## Writing a plugin

1. Create `MyPlugin.cpp` in this folder (the build globs `Core/Plugin/*.cpp`):

```cpp
#include "Plugin.h"

#ifdef DRUMBOY_PLUGINS

#include "lcd/Lcd.h"

class StepFlash : public Plugin {
   public:
    const char* id() const override { return "step_flash"; }
    const char* name() const override { return "Step Flash"; }

    void onEvent(const PluginEvent& e) override {
        if (e.type == PLUGIN_EVENT_STEP) step = e.a | (e.b << 8);
    }

    void onFrame(Lcd& lcd) override {
        if (step == drawn) return;                      // Draw only on change: the LCD bus is slow
        drawn = step;
        lcd.setForeColor(((step & 3) == 0) ? RED : GRAY_50);
        lcd.fillRect(930, 6, 8, 8);
    }

   private:
    uint16_t step = 0, drawn = 0xFFFF;
};

static StepFlash stepFlash;

Plugin* builtin_stepFlash() {
    return &stepFlash;
}

#endif
```

2. Register it in `BuiltinPlugins.cpp` (registration order = drawing order; at most 8 plugins, `kPluginMaxCount`):

```cpp
Plugin* builtin_stepFlash();
...
pluginHost_register(builtin_stepFlash());
```

3. Add `step_flash = off  # what it does` to `02 Software/Sd Card/Plugins/plugins.txt`, a `StepFlash.md` beside the source, and a CHANGELOG entry; bump `VERSION`.
4. Build, copy the package and `plugins.txt` to the card, switch it on (in the file or the manager), restart.

## Rules of thumb

- **Where to draw:** the top strip (y 0–20) is empty in every stock layout: line y=6 (CPU meter) and y=16 (hook monitor, messages). Elsewhere you will fight the stock UI's redraws — use show mode instead.
- **Draw only what changed.** The LCD is a 16-bit bit-banged bus; full-screen redraws take tens of ms.
- **Time per frame:** the main loop also runs the stock UI. Keep `onFrame` to a few ms; show mode may use more (measure the frame and adapt the detail to stay smooth).
- **Memory:** RAM_D1 is ~95% full, and since stock V1.10 the DSP state fills DTCM too (about 8 KB left). Small, speed-critical tables can still go to DTCM: `static float table[N] __attribute__((section(".DTCMRAM")));`. DTCM is CPU-only: never hand it to DMA (FatFs, LCD DMA). Large tables go to the plugin region in SDRAM (224 KB at 0xC0F80000, `STM32H723ZGTX_FLASH.ld`): `__attribute__((section(".SDRAM_PLUGIN")))`. It is slower than DTCM and not usable before the FMC is up, so no objects with constructors there. Neither section is zeroed at boot: initialise in `onStart`.
- **SD card:** the host borrows `controller.sd.file`; don't add another `FIL` (4 KB each). Never access the card from `onEvent` during playback-critical paths if avoidable.
- **Names:** stock `Global.h` defines many globals (e.g. `sinTable`); prefix yours.
- **Interrupts:** never call plugin code from a hook directly; push an event. Hooks that run in interrupts (`AUDIO_TAP`, `BEAT_GATE`) must be tiny and allocation-free.
- **Stock check:** after touching stock files, build `Stock` and compare against a `Stock` build made before the change (on base 1.01: against the official binary).
- **Watchdogs (base 1.11):** a main loop that does not come round for 20 seconds is taken for a hang and the unit restarts. A plugin that must block for seconds outside the SD driver calls `watchdog_feed()`. See [development.md](../../../../docs/development.md#watchdogs-and-the-crash-record).
