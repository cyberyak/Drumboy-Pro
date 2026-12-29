// Game controllers play the panel: buttons, D-pad and triggers press keys,
// sticks turn knobs.
//
// The mapping engine works on named inputs ("south", "lt", "lx") and knows
// nothing about devices, so the `gamepad` command can feed it in headless runs.
// The SDL part at the end opens controllers as they are plugged in and passes
// their events to the engine.

#include <SDL3/SDL.h>

#include <algorithm>
#include <atomic>
#include <chrono>
#include <cmath>
#include <condition_variable>
#include <cstdio>
#include <cstdlib>
#include <deque>
#include <fstream>
#include <map>
#include <mutex>
#include <sstream>
#include <string>
#include <thread>
#include <vector>

#include "sim.h"

namespace sim {

/* Inputs -------------------------------------------------------- */

// Buttons 0 … SDL_GAMEPAD_BUTTON_COUNT-1 are SDL's; the two triggers follow as buttons
enum { kButtonLt = SDL_GAMEPAD_BUTTON_COUNT, kButtonRt, kButtonCount };
enum { kAxisLx, kAxisLy, kAxisRx, kAxisRy, kStickAxes, kAxisLt = kStickAxes, kAxisRt, kAxisCount };  // SDL_GamepadAxis order

struct InputName {
    const char* name;
    int id;
};

// The first name of a button is the one printed back. Face buttons are named by
// position, as SDL reports them; a/b/x/y follow the Xbox layout.
static const InputName kButtonNames[] = {
    {"south", SDL_GAMEPAD_BUTTON_SOUTH},
    {"a", SDL_GAMEPAD_BUTTON_SOUTH},
    {"cross", SDL_GAMEPAD_BUTTON_SOUTH},
    {"east", SDL_GAMEPAD_BUTTON_EAST},
    {"b", SDL_GAMEPAD_BUTTON_EAST},
    {"circle", SDL_GAMEPAD_BUTTON_EAST},
    {"west", SDL_GAMEPAD_BUTTON_WEST},
    {"x", SDL_GAMEPAD_BUTTON_WEST},
    {"square", SDL_GAMEPAD_BUTTON_WEST},
    {"north", SDL_GAMEPAD_BUTTON_NORTH},
    {"y", SDL_GAMEPAD_BUTTON_NORTH},
    {"triangle", SDL_GAMEPAD_BUTTON_NORTH},
    {"back", SDL_GAMEPAD_BUTTON_BACK},
    {"create", SDL_GAMEPAD_BUTTON_BACK},
    {"select", SDL_GAMEPAD_BUTTON_BACK},
    {"view", SDL_GAMEPAD_BUTTON_BACK},
    {"guide", SDL_GAMEPAD_BUTTON_GUIDE},
    {"ps", SDL_GAMEPAD_BUTTON_GUIDE},
    {"start", SDL_GAMEPAD_BUTTON_START},
    {"options", SDL_GAMEPAD_BUTTON_START},
    {"menu", SDL_GAMEPAD_BUTTON_START},
    {"l3", SDL_GAMEPAD_BUTTON_LEFT_STICK},
    {"r3", SDL_GAMEPAD_BUTTON_RIGHT_STICK},
    {"lb", SDL_GAMEPAD_BUTTON_LEFT_SHOULDER},
    {"l1", SDL_GAMEPAD_BUTTON_LEFT_SHOULDER},
    {"rb", SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER},
    {"r1", SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER},
    {"dpup", SDL_GAMEPAD_BUTTON_DPAD_UP},
    {"dpdown", SDL_GAMEPAD_BUTTON_DPAD_DOWN},
    {"dpleft", SDL_GAMEPAD_BUTTON_DPAD_LEFT},
    {"dpright", SDL_GAMEPAD_BUTTON_DPAD_RIGHT},
    {"misc1", SDL_GAMEPAD_BUTTON_MISC1},
    {"mic", SDL_GAMEPAD_BUTTON_MISC1},
    {"paddle1", SDL_GAMEPAD_BUTTON_RIGHT_PADDLE1},
    {"paddle2", SDL_GAMEPAD_BUTTON_LEFT_PADDLE1},
    {"paddle3", SDL_GAMEPAD_BUTTON_RIGHT_PADDLE2},
    {"paddle4", SDL_GAMEPAD_BUTTON_LEFT_PADDLE2},
    {"touchpad", SDL_GAMEPAD_BUTTON_TOUCHPAD},
    {"lt", kButtonLt},
    {"l2", kButtonLt},
    {"rt", kButtonRt},
    {"r2", kButtonRt},
};

static const InputName kAxisNames[] = {
    {"lx", kAxisLx}, {"ly", kAxisLy}, {"rx", kAxisRx}, {"ry", kAxisRy}, {"lt", kAxisLt}, {"l2", kAxisLt}, {"rt", kAxisRt}, {"r2", kAxisRt},
};

static int buttonId(const std::string& name) {
    for (const InputName& n : kButtonNames) {
        if (name == n.name) return n.id;
    }
    return -1;
}

static int axisId(const std::string& name, bool sticksOnly) {
    for (const InputName& n : kAxisNames) {
        if (name == n.name && !(sticksOnly && n.id >= kStickAxes)) return n.id;
    }
    return -1;
}

static const char* buttonName(int id) {
    for (const InputName& n : kButtonNames) {
        if (n.id == id) return n.name;
    }
    return "?";
}

static std::string buttonNames(uint32_t buttons) {              // "lt+dpleft"
    std::string out;
    for (int id = kButtonCount - 1; id >= 0; id--) {            // Triggers first: they are the usual layer buttons
        if (buttons & (1u << id)) out += std::string(out.empty() ? "" : "+") + buttonName(id);
    }
    return out;
}

/* Mapping ------------------------------------------------------- */

struct KeyBinding {
    uint32_t held;                                              // Buttons that have to be down already
    int button;
    std::vector<std::string> keys;                              // Panel keys, pressed in this order; none = does nothing
};

struct KnobBinding {
    uint32_t held;
    int axis;
    int knob;                                                   // 0-7, -1 = does nothing
    float rate;                                                 // Detents per second at full tilt, negative reverses, 0 = the map's rate
};

struct Map {
    std::vector<KeyBinding> keys;
    std::vector<KnobBinding> knobs;
    float deadzone = 0.12f;                                     // Stick travel that is ignored
    float trigger = 0.5f;                                       // Trigger travel that counts as pressed
    float rate = 30.0f;
    std::string source = "built-in";
};

// The built-in mapping, in the same text form as a mapping file (--print-gamepad-map)
static const char* kDefaultMap = R"(# Drumboy Pro simulator: gamepad mapping (these are the built-in defaults).
#
#   [BUTTON+]BUTTON = KEY[+KEY...]   press panel keys (names as `simctl keys` lists them)
#   [BUTTON+]AXIS = knob N [RATE]    a stick axis turns knob 1-8; RATE = detents per second
#                                    at full tilt, negative reverses (right and up are clockwise)
#   INPUT = none                     the input does nothing
#   deadzone = 0.12                  stick travel that is ignored (0-1)
#   trigger = 0.5                    trigger travel that counts as pressed (0-1)
#   rate = 30                        knob rate for bindings without their own
#   clear                            forget every binding above this line
#
# Buttons are named by position, with the DualSense name in brackets:
#   south (Cross), east (Circle), west (Square), north (Triangle), dpup dpdown dpleft dpright,
#   lb (L1), rb (R1), lt (L2), rt (R2), l3 r3 (stick clicks), back (Create), start (Options),
#   guide (PS), touchpad (touchpad click), misc1 (mic), paddle1-4. Stick axes: lx ly rx ry.
# Other names work too: a b x y, cross circle square triangle, l1 r1 l2 r2, create options ps.
#
# Buttons before the last + have to be held first. Of the bindings that fit, the one
# with the most held buttons wins. A button or stick keeps the job it started with
# until it is released, so changing layer never presses or turns anything by itself.

# Layers: no shoulder button = Main, lb (L1) = Left, rb (R1) = Right, both = Both.

# Main: the keypad and transport
dpup     = UP
dpdown   = DOWN
dpleft   = LEFT
dpright  = RIGHT
south    = ADD                # Bottom (Cross): printed SELECT
east     = CENTER             # Right (Circle): printed GLOBAL
west     = PLAYSTOP           # Left (Square)
north    = REC                # Top (Triangle)
start    = STYLE              # Options
back     = CLEAR              # Create
lt       = MUTE               # L2, in every layer: hold it and hit a pad
rt       = FILL               # R2, in every layer
l3       = COPY
r3       = PASTE
touchpad = SONG
misc1    = RESET

# Left (L1 held): pads 1-10, clockwise from the left on each side
lb+dpleft  = LAYER_0
lb+dpup    = LAYER_1
lb+dpright = LAYER_2
lb+dpdown  = LAYER_3
lb+back    = LAYER_4
lb+start   = LAYER_5
lb+west    = LAYER_6
lb+north   = LAYER_7
lb+east    = LAYER_8
lb+south   = LAYER_9

# Right (R1 held): page keys, first half (same clockwise order)
rb+dpleft  = FILE
rb+dpup    = DRUMKIT
rb+dpright = MIXER
rb+dpdown  = RHYTHM
rb+west    = METRONOME
rb+north   = IO
rb+east    = FILTER_0
rb+south   = FILTER_1
rb+l3      = SONG             # A second place, for pads without a touchpad or a mic button
rb+r3      = RESET

# Both (L1 and R1 held): page keys, second half
lb+rb+dpleft  = EQ
lb+rb+dpup    = EFFECT_0
lb+rb+dpright = EFFECT_1
lb+rb+dpdown  = REVERB
lb+rb+west    = LFO
lb+rb+north   = LAYER_INST
lb+rb+east    = LAYER_SONG
lb+rb+south   = KNOB

# Sticks nudge the knobs: Main the top row, Left (L1 held) the bottom row
lx    = knob 1
ly    = knob 2
rx    = knob 3
ry    = knob 4
lb+lx = knob 5
lb+ly = knob 6
lb+rx = knob 7
lb+ry = knob 8
)";

static std::string lower(std::string s) {
    for (char& c : s) c = static_cast<char>(tolower(static_cast<unsigned char>(c)));
    return s;
}

static std::string trim(const std::string& s) {
    size_t begin = s.find_first_not_of(" \t\r\n"), end = s.find_last_not_of(" \t\r\n");
    return begin == std::string::npos ? "" : s.substr(begin, end - begin + 1);
}

static std::vector<std::string> split(const std::string& s, char sep) {
    std::vector<std::string> parts;
    std::string part;
    std::istringstream in(s);
    while (std::getline(in, part, sep)) {
        part = trim(part);
        if (!part.empty()) parts.push_back(part);
    }
    return parts;
}

// Spelled as panelKey takes it, so a typo is reported when the mapping is read
static bool panelKeyName(std::string& key) {
    for (char& c : key) c = static_cast<char>(toupper(static_cast<unsigned char>(c)));
    if (key == "PLAY" || key == "STOP") key = "PLAYSTOP";
    if (key.size() == 1 && isdigit(static_cast<unsigned char>(key[0]))) key = "LAYER_" + key;
    for (const std::string& name : panelKeyNames()) {
        if (name == key) return true;
    }
    return false;
}

// One line of a mapping; returns what is wrong with it, empty = fine
static std::string parseLine(Map& map, std::string line) {
    size_t comment = line.find('#');
    if (comment != std::string::npos) line.erase(comment);
    line = trim(line);
    if (line.empty()) return "";
    if (lower(line) == "clear") {
        map.keys.clear();
        map.knobs.clear();
        return "";
    }
    size_t equals = line.find('=');
    if (equals == std::string::npos) return "expected `INPUT = KEY`, `AXIS = knob N` or `clear`";
    std::string left = lower(trim(line.substr(0, equals))), right = trim(line.substr(equals + 1));
    if (right.empty()) return "nothing after =";

    if (left == "deadzone" || left == "trigger" || left == "rate") {
        float value = strtof(right.c_str(), nullptr);
        if (left == "rate") {
            if (value <= 0) return "rate must be above 0";
            map.rate = value;
        } else {
            if (value <= 0 || value >= 1) return left + " must be between 0 and 1";
            (left == "deadzone" ? map.deadzone : map.trigger) = value;
        }
        return "";
    }

    std::vector<std::string> inputs = split(left, '+');
    if (inputs.empty()) return "no input before =";
    uint32_t held = 0;
    for (size_t i = 0; i + 1 < inputs.size(); i++) {
        int id = buttonId(inputs[i]);
        if (id < 0) return "unknown button " + inputs[i];
        held |= 1u << id;
    }
    std::vector<std::string> words;
    std::istringstream in(right);
    for (std::string word; in >> word;) words.push_back(word);
    bool none = words.size() == 1 && lower(words[0]) == "none";

    int axis = axisId(inputs.back(), true);
    if (axis >= 0) {
        KnobBinding binding{held, axis, -1, 0};
        if (!none) {
            if (lower(words[0]) != "knob" || words.size() < 2 || words.size() > 3) return "a stick axis takes `knob N [RATE]` or `none`";
            int knob = atoi(words[1].c_str());
            if (knob < 1 || knob > 8) return "knob must be 1-8";
            binding.knob = knob - 1;
            if (words.size() == 3) {
                binding.rate = strtof(words[2].c_str(), nullptr);
                if (binding.rate == 0) return "rate must not be 0";
            }
        }
        for (KnobBinding& old : map.knobs) {
            if (old.held == held && old.axis == axis) {
                old = binding;
                return "";
            }
        }
        map.knobs.push_back(binding);
        return "";
    }

    int button = buttonId(inputs.back());
    if (button < 0) return "unknown input " + inputs.back();
    KeyBinding binding{held & ~(1u << button), button, {}};
    if (!none) {
        std::string joined;
        for (const std::string& word : words) joined += word;   // "FILL + STYLE" is fine too
        for (std::string key : split(joined, '+')) {
            if (!panelKeyName(key)) return "unknown panel key " + key;
            binding.keys.push_back(key);
        }
    }
    for (KeyBinding& old : map.keys) {
        if (old.held == binding.held && old.button == button) {
            old = binding;
            return "";
        }
    }
    map.keys.push_back(binding);
    return "";
}

static std::vector<std::string> parseText(Map& map, std::istream& text) {
    std::vector<std::string> errors;
    std::string line;
    for (int number = 1; std::getline(text, line); number++) {
        std::string error = parseLine(map, line);
        if (!error.empty()) errors.push_back("line " + std::to_string(number) + ": " + error);
    }
    return errors;
}

static Map defaultMap() {
    Map map;
    std::istringstream text(kDefaultMap);
    for (const std::string& error : parseText(map, text)) fprintf(stderr, "sim: built-in gamepad mapping, %s\n", error.c_str());
    return map;
}

// The user's mapping goes on top of the defaults, so a file only lists what it changes
static std::vector<std::string> loadFile(Map& map, const std::string& path) {
    std::ifstream file(path);
    if (!file) return {"cannot open " + path};
    std::vector<std::string> errors = parseText(map, file);
    map.source = path;
    return errors;
}

std::string gamepadDefaultMap() { return kDefaultMap; }

std::string gamepadMapPath() {
    if (!options.gamepadMap.empty()) return options.gamepadMap;
    const char* data = getenv("DRUMBOY_SIM_DATA");              // Same folder as the card images (tools/sim_env.sh)
    if (data && *data) return std::string(data) + "/gamepad.txt";
    const char* home = getenv("HOME");
    return std::string(home ? home : ".") + "/Library/Application Support/DrumboySim/gamepad.txt";
}

/* Engine -------------------------------------------------------- */

using Clock = std::chrono::steady_clock;

static const uint32_t kKeyGapMs = 30;                           // Between the keys of one binding: the firmware scans a change at a time

struct KeyChange {
    std::string key;
    bool down;
    uint32_t delayMs;                                           // Wait before it
};

static std::mutex padMutex;                                     // Guards everything below
static std::condition_variable wake;
static Map map;
static bool mapLoaded = false;
static uint32_t heldButtons = 0;
static std::vector<std::string> latched[kButtonCount];          // Keys each held button pressed, released with it
static std::map<std::string, int> keyHolds;                     // Buttons holding each panel key
static std::deque<KeyChange> keyQueue;
static float axisValue[kStickAxes] = {};
static int axisKnob[kStickAxes] = {-1, -1, -1, -1};             // Knob each stick axis is turning now
static float axisTurn[kStickAxes] = {};                         // Detents not played yet
static float axisRate[kStickAxes] = {};                         // Rate of the binding it started with
static bool workerStarted = false;

static void loadMap() {                                         // Defaults, then the user's file if there is one
    map = defaultMap();
    std::string path = gamepadMapPath();
    std::ifstream probe(path);
    if (!probe && options.gamepadMap.empty()) return;           // No file in the default place: built-in mapping
    for (const std::string& error : loadFile(map, path)) fprintf(stderr, "sim: gamepad mapping %s: %s\n", path.c_str(), error.c_str());
}

static void ensureMap() {
    if (mapLoaded) return;
    mapLoaded = true;
    loadMap();
}

static void queueKey(const std::string& key, bool down, uint32_t delayMs) {
    int& holds = keyHolds[key];                                 // Two buttons on one key: it stays down until both are up
    if (down ? holds++ == 0 : (holds > 0 && --holds == 0)) keyQueue.push_back({key, down, delayMs});
}

template <class Binding>
static const Binding* pick(const std::vector<Binding>& bindings, int Binding::*input, int id, uint32_t held) {
    const Binding* best = nullptr;
    for (const Binding& b : bindings) {
        if (b.*input != id || (b.held & held) != b.held) continue;
        if (!best || __builtin_popcount(b.held) >= __builtin_popcount(best->held)) best = &b;
    }
    return best;
}

static bool sticksBusy() {
    for (int axis = 0; axis < kStickAxes; axis++) {
        if (axisKnob[axis] >= 0 || std::fabs(axisValue[axis]) >= map.deadzone * 0.8f) return true;
    }
    return false;
}

static void turnKnobs(float seconds) {
    for (int axis = 0; axis < kStickAxes; axis++) {
        float value = axisValue[axis], tilt = std::fabs(value);
        // Starting takes a little more tilt than keeping on, and of a stick's two axes only the larger one turns
        float edge = map.deadzone * (axisKnob[axis] >= 0 ? 0.8f : 1.0f);
        bool pushed = tilt >= edge && tilt >= std::fabs(axisValue[axis ^ 1]);
        if (!pushed) {
            axisKnob[axis] = -1;
            continue;
        }
        if (axisKnob[axis] < 0) {                               // A pushed stick keeps its knob when the layer changes
            const KnobBinding* binding = pick(map.knobs, &KnobBinding::axis, axis, heldButtons);
            if (!binding || binding->knob < 0) continue;
            axisKnob[axis] = binding->knob;
            axisRate[axis] = binding->rate != 0 ? binding->rate : map.rate;
            axisTurn[axis] = 1.0f;                              // A nudge is one detent straight away
        }
        int knob = axisKnob[axis];
        float rate = axisRate[axis];
        float travel = std::min(1.0f, std::max(0.0f, (tilt - map.deadzone) / (1.0f - map.deadzone)));
        axisTurn[axis] += travel * travel * std::fabs(rate) * seconds;
        int detents = static_cast<int>(axisTurn[axis]);
        if (!detents) continue;
        axisTurn[axis] -= static_cast<float>(detents);
        bool clockwise = (value > 0) != ((axis & 1) != 0);      // Stick up reads negative; right and up are clockwise
        if (rate < 0) clockwise = !clockwise;
        panelTurnAsync(knob, clockwise ? detents : -detents);
    }
}

// Plays queued key changes in order and turns knobs while a stick is tilted
static void worker() {
    std::unique_lock<std::mutex> lock(padMutex);
    Clock::time_point last = Clock::now();
    while (true) {
        if (!keyQueue.empty()) {
            KeyChange change = keyQueue.front();
            keyQueue.pop_front();
            lock.unlock();
            if (change.delayMs) std::this_thread::sleep_for(std::chrono::milliseconds(change.delayMs));
            panelKey(change.key, change.down);
            lock.lock();
            continue;
        }
        if (!sticksBusy()) {
            wake.wait(lock);
            last = Clock::now();
            continue;
        }
        Clock::time_point now = Clock::now();
        turnKnobs(std::min(0.05f, std::chrono::duration<float>(now - last).count()));
        last = now;
        wake.wait_for(lock, std::chrono::milliseconds(10));
    }
}

static void setButton(int button, bool down) {
    ensureMap();
    if (!workerStarted) {
        workerStarted = true;
        std::thread(worker).detach();
    }
    uint32_t bit = 1u << button;
    if (down == ((heldButtons & bit) != 0)) return;
    std::vector<std::string>& keys = latched[button];
    if (down) {
        heldButtons |= bit;
        const KeyBinding* binding = pick(map.keys, &KeyBinding::button, button, heldButtons & ~bit);
        if (binding) keys = binding->keys;
        for (size_t i = 0; i < keys.size(); i++) queueKey(keys[i], true, i ? kKeyGapMs : 0);
    } else {
        heldButtons &= ~bit;
        for (size_t i = keys.size(); i-- > 0;) queueKey(keys[i], false, i + 1 < keys.size() ? kKeyGapMs : 0);
        keys.clear();
    }
    wake.notify_one();
}

static void setAxis(int axis, float value) {                    // Sticks -1 … 1, triggers 0 … 1
    ensureMap();
    value = std::min(1.0f, std::max(-1.0f, value));
    if (axis >= kStickAxes) {
        int button = axis == kAxisLt ? kButtonLt : kButtonRt;
        bool down = (heldButtons & (1u << button)) != 0;
        if (!down && value >= map.trigger) setButton(button, true);
        if (down && value < map.trigger * 0.6f) setButton(button, false);  // Lets go clearly below where it pressed
        return;
    }
    axisValue[axis] = value;
    if (!workerStarted) {
        workerStarted = true;
        std::thread(worker).detach();
    }
    wake.notify_one();
}

static void releaseAll() {
    for (int button = 0; button < kButtonCount; button++) setButton(button, false);
    for (float& value : axisValue) value = 0;
    for (int& knob : axisKnob) knob = -1;
    wake.notify_one();
}

static std::string heldKeys() {
    std::string out;
    for (const auto& key : keyHolds) {
        if (key.second > 0) out += std::string(out.empty() ? "" : ",") + key.first;
    }
    return out.empty() ? "none" : out;
}

std::string gamepadKeys() {
    std::lock_guard<std::mutex> lock(padMutex);
    return heldKeys();
}

/* Controllers (SDL) --------------------------------------------- */

struct Pad {
    SDL_JoystickID id;
    SDL_Gamepad* handle;
    std::string name;
};

static std::atomic<bool> sdlReady(false);                       // The window started the gamepad subsystem
static std::vector<Pad> pads;                                   // Open controllers (padMutex)
static SDL_JoystickID virtualId = 0;                            // `gamepad plug`: a controller made of software
static SDL_Joystick* virtualPad = nullptr;

void gamepadWindowInit() {
    // The pad keeps playing while another window has the keyboard (e.g. the manual)
    SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
    if (!SDL_InitSubSystem(SDL_INIT_GAMEPAD)) {
        fprintf(stderr, "sim: gamepads are off: %s\n", SDL_GetError());
        return;
    }
    {
        std::lock_guard<std::mutex> lock(padMutex);
        ensureMap();                                            // Mapping file mistakes show at start, not at the first press
    }
    sdlReady = true;
}

bool gamepadWindowEvent(const SDL_Event& event) {
    switch (event.type) {
        case SDL_EVENT_GAMEPAD_ADDED: {                         // Also sent at start for the ones already there
            std::lock_guard<std::mutex> lock(padMutex);
            for (const Pad& pad : pads) {
                if (pad.id == event.gdevice.which) return true;
            }
            SDL_Gamepad* handle = SDL_OpenGamepad(event.gdevice.which);
            if (!handle) {
                fprintf(stderr, "sim: cannot open gamepad: %s\n", SDL_GetError());
                return true;
            }
            const char* name = SDL_GetGamepadName(handle);
            const char* type = SDL_GetGamepadStringForType(SDL_GetGamepadType(handle));
            std::string label = name ? name : "Gamepad";
            if (SDL_GetGamepadType(handle) == SDL_GAMEPAD_TYPE_PS5) label = "DualSense";  // Short, as on the controller's box
            pads.push_back({event.gdevice.which, handle, label});
            printf("sim: gamepad connected: %s (%s layout), mapping %s\n", pads.back().name.c_str(), type ? type : "standard",
                   map.source.c_str());
            return true;
        }
        case SDL_EVENT_GAMEPAD_REMOVED: {
            std::lock_guard<std::mutex> lock(padMutex);
            for (size_t i = 0; i < pads.size(); i++) {
                if (pads[i].id != event.gdevice.which) continue;
                printf("sim: gamepad disconnected: %s\n", pads[i].name.c_str());
                SDL_CloseGamepad(pads[i].handle);
                pads.erase(pads.begin() + static_cast<long>(i));
                releaseAll();                                   // Nothing stays stuck down
                break;
            }
            return true;
        }
        case SDL_EVENT_GAMEPAD_BUTTON_DOWN:
        case SDL_EVENT_GAMEPAD_BUTTON_UP: {
            std::lock_guard<std::mutex> lock(padMutex);
            if (event.gbutton.button < SDL_GAMEPAD_BUTTON_COUNT) setButton(event.gbutton.button, event.gbutton.down);
            return true;
        }
        case SDL_EVENT_GAMEPAD_AXIS_MOTION: {
            std::lock_guard<std::mutex> lock(padMutex);
            if (event.gaxis.axis < kAxisCount) setAxis(event.gaxis.axis, static_cast<float>(event.gaxis.value) / 32767.0f);
            return true;
        }
        default:
            return false;
    }
}

std::string gamepadName() {
    std::lock_guard<std::mutex> lock(padMutex);
    return pads.empty() ? "" : pads.front().name;
}

// Layer = the held buttons that other bindings wait for. With the shoulder buttons
// as layer buttons (the built-in mapping) it has a name: Main, Left, Right, Both.
static std::string layerName() {
    uint32_t layerButtons = 0;
    for (const KeyBinding& b : map.keys) layerButtons |= b.held;
    for (const KnobBinding& b : map.knobs) layerButtons |= b.held;
    uint32_t held = heldButtons & layerButtons, lb = 1u << SDL_GAMEPAD_BUTTON_LEFT_SHOULDER, rb = 1u << SDL_GAMEPAD_BUTTON_RIGHT_SHOULDER;
    if (!held) return "Main";
    if (held == lb) return "Left";
    if (held == rb) return "Right";
    if (held == (lb | rb)) return "Both";
    return buttonNames(held);
}

std::string gamepadLayer() {
    std::lock_guard<std::mutex> lock(padMutex);
    ensureMap();
    return layerName();
}

std::string gamepadBadge() {                                    // "DualSense: Main"
    std::lock_guard<std::mutex> lock(padMutex);
    if (pads.empty()) return "";
    return pads.front().name + ": " + layerName();
}

int gamepadCount() {
    std::lock_guard<std::mutex> lock(padMutex);
    return static_cast<int>(pads.size());
}

/* `gamepad` command --------------------------------------------- */

static void sleepMs(uint32_t ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }

// Feeds one input: through the software controller if one is plugged in (the whole
// SDL path, as a real pad), else straight into the mapping
static void inject(int button, bool down) {
    std::lock_guard<std::mutex> lock(padMutex);
    if (!virtualPad) {
        setButton(button, down);
    } else if (button < SDL_GAMEPAD_BUTTON_COUNT) {
        SDL_SetJoystickVirtualButton(virtualPad, button, down);
    } else {
        SDL_SetJoystickVirtualAxis(virtualPad, button == kButtonLt ? SDL_GAMEPAD_AXIS_LEFT_TRIGGER : SDL_GAMEPAD_AXIS_RIGHT_TRIGGER,
                                   down ? SDL_JOYSTICK_AXIS_MAX : SDL_JOYSTICK_AXIS_MIN);
    }
}

static void injectAxis(int axis, float value) {
    std::lock_guard<std::mutex> lock(padMutex);
    if (!virtualPad) {
        setAxis(axis, value);
    } else if (axis < kStickAxes) {
        SDL_SetJoystickVirtualAxis(virtualPad, axis, static_cast<Sint16>(std::min(1.0f, std::max(-1.0f, value)) * 32767.0f));
    } else {                                                    // A trigger at rest is the axis minimum
        float travel = std::min(1.0f, std::max(0.0f, value));
        SDL_SetJoystickVirtualAxis(virtualPad, axis, static_cast<Sint16>(SDL_JOYSTICK_AXIS_MIN + travel * 65535.0f));
    }
}

// Waits until the keys of the last input are on the panel
static void settle() {
    bool viaWindow;
    {
        std::lock_guard<std::mutex> lock(padMutex);
        viaWindow = virtualPad != nullptr;
    }
    if (viaWindow) sleepMs(50);                                 // The window takes the event on its next frame
    for (int i = 0; i < 200; i++) {
        {
            std::lock_guard<std::mutex> lock(padMutex);
            if (keyQueue.empty()) break;
        }
        sleepMs(5);
    }
    sleepMs(kKeyGapMs);
}

static bool padOpen(SDL_JoystickID id) {
    std::lock_guard<std::mutex> lock(padMutex);
    for (const Pad& pad : pads) {
        if (pad.id == id) return true;
    }
    return false;
}

static std::string attach(SDL_JoystickID& id) {
    std::lock_guard<std::mutex> lock(padMutex);
    if (virtualPad) return "ok already plugged in";
    SDL_VirtualJoystickDesc desc;
    SDL_INIT_INTERFACE(&desc);
    desc.type = SDL_JOYSTICK_TYPE_GAMEPAD;
    desc.naxes = SDL_GAMEPAD_AXIS_COUNT;
    desc.nbuttons = SDL_GAMEPAD_BUTTON_COUNT;
    desc.name = "Simulated gamepad";
    virtualId = SDL_AttachVirtualJoystick(&desc);
    virtualPad = virtualId ? SDL_OpenJoystick(virtualId) : nullptr;
    if (!virtualPad) {
        std::string error = SDL_GetError();
        if (virtualId) SDL_DetachVirtualJoystick(virtualId);
        virtualId = 0;
        return "error cannot make a gamepad: " + error;
    }
    id = virtualId;
    return "";
}

static std::string plug() {
    if (!sdlReady) return "error gamepad plug needs the window (headless runs feed the mapping directly)";
    SDL_JoystickID id = 0;
    std::string reply = attach(id);
    if (!reply.empty()) return reply;
    for (int i = 0; i < 200 && !padOpen(id); i++) sleepMs(10);  // The window opens it, as it does a real one
    return padOpen(id) ? "ok" : "error the window did not open the gamepad";
}

static std::string unplug() {
    SDL_JoystickID id;
    {
        std::lock_guard<std::mutex> lock(padMutex);
        if (!virtualPad) return "ok not plugged in";
        id = virtualId;
        SDL_CloseJoystick(virtualPad);
        SDL_DetachVirtualJoystick(virtualId);
        virtualPad = nullptr;
        virtualId = 0;
    }
    for (int i = 0; i < 200 && padOpen(id); i++) sleepMs(10);
    return "ok";
}

static std::string describeMap() {
    std::string out;
    for (const KeyBinding& b : map.keys) {
        std::string keys;
        for (const std::string& key : b.keys) keys += (keys.empty() ? "" : "+") + key;
        out += " " + (b.held ? buttonNames(b.held) + "+" : "") + buttonName(b.button) + "=" + (keys.empty() ? "none" : keys);
    }
    for (const KnobBinding& b : map.knobs) {
        out += " " + (b.held ? buttonNames(b.held) + "+" : "") + kAxisNames[b.axis].name + "=" +
               (b.knob < 0 ? "none" : "knob" + std::to_string(b.knob + 1));
    }
    return out;
}

std::string gamepadCommand(const std::vector<std::string>& args) {
    static const char* kUsage =
        "error usage: gamepad [status] | down BUTTON | up BUTTON | press BUTTON[+BUTTON...] [hold_ms] | axis lx|ly|rx|ry|lt|rt VALUE | "
        "plug | unplug | map | bind LINE | load FILE | reset | buttons";
    std::string action = args.empty() ? "status" : lower(args[0]);

    if (action == "status") {
        std::lock_guard<std::mutex> lock(padMutex);
        ensureMap();
        std::string names;
        for (const Pad& pad : pads) names += (names.empty() ? "" : ", ") + pad.name;
        std::string buttons = buttonNames(heldButtons);
        return "ok pads=" + std::to_string(pads.size()) + " names=\"" + names + "\" buttons=" + (buttons.empty() ? "none" : buttons) +
               " layer=" + layerName() + " keys=" + heldKeys() + " map=" + map.source;
    }
    if (action == "down" || action == "up") {
        int button = args.size() == 2 ? buttonId(lower(args[1])) : -1;
        if (button < 0) return args.size() == 2 ? "error unknown gamepad button " + args[1] + " (see `gamepad buttons`)" : kUsage;
        inject(button, action == "down");
        settle();
        return "ok";
    }
    if (action == "press") {
        if (args.size() < 2) return kUsage;
        std::vector<int> buttons;
        for (const std::string& name : split(lower(args[1]), '+')) {
            if (buttonId(name) < 0) return "error unknown gamepad button " + name + " (see `gamepad buttons`)";
            buttons.push_back(buttonId(name));
        }
        for (int button : buttons) {
            inject(button, true);
            settle();
        }
        sleepMs(args.size() > 2 ? static_cast<uint32_t>(strtoul(args[2].c_str(), nullptr, 10)) : 80);
        for (auto it = buttons.rbegin(); it != buttons.rend(); ++it) {
            inject(*it, false);
            settle();
        }
        sleepMs(50);
        return "ok";
    }
    if (action == "axis") {
        int axis = args.size() == 3 ? axisId(lower(args[1]), false) : -1;
        if (axis < 0) return kUsage;
        injectAxis(axis, strtof(args[2].c_str(), nullptr));
        settle();
        return "ok";
    }
    if (action == "plug") return plug();
    if (action == "unplug") return unplug();
    if (action == "buttons") {
        std::string out = "ok";
        for (const InputName& n : kButtonNames) out += std::string(" ") + n.name;
        return out + " | axes: lx ly rx ry lt rt";
    }

    if (action == "reset") {                                    // Back to the built-in mapping, whatever the user's file says
        {
            std::lock_guard<std::mutex> lock(padMutex);
            releaseAll();
            map = defaultMap();
        }
        settle();
        return "ok";
    }
    if (action == "load") {
        if (args.size() < 2) return kUsage;
        std::string path;
        for (size_t i = 1; i < args.size(); i++) path += (i > 1 ? " " : "") + args[i];  // Paths with spaces arrive in pieces
        Map loaded = defaultMap();
        std::vector<std::string> errors = loadFile(loaded, path);
        if (!errors.empty()) {
            std::string out = "error";
            for (const std::string& error : errors) out += " " + error + ";";
            return out;
        }
        size_t bindings = loaded.keys.size() + loaded.knobs.size();
        {
            std::lock_guard<std::mutex> lock(padMutex);
            releaseAll();
            map = loaded;
        }
        settle();
        return "ok " + std::to_string(bindings) + " bindings";
    }

    std::lock_guard<std::mutex> lock(padMutex);
    ensureMap();
    if (action == "map") return "ok" + describeMap() + " | deadzone=" + std::to_string(map.deadzone) + " trigger=" + std::to_string(map.trigger) +
                                " rate=" + std::to_string(map.rate) + " | from " + map.source;
    if (action == "bind") {                                     // One mapping line, to try a binding without a file
        std::string line;
        for (size_t i = 1; i < args.size(); i++) line += (i > 1 ? " " : "") + args[i];
        std::string error = parseLine(map, line);
        return error.empty() ? "ok" : "error " + error;
    }
    return kUsage;
}

}  // namespace sim
