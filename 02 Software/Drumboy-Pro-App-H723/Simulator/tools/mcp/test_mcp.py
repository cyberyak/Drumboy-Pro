#!/usr/bin/env python3
"""Tests for drumboy_sim_mcp.py: starts the server and speaks MCP to it over stdin/stdout.

    python3 test_mcp.py --quick                         # protocol only, no simulator, a few seconds
    python3 test_mcp.py --card CARD.img                 # everything, about three minutes
    python3 test_mcp.py --card CARD.img --old-card OLD.img --only load

    --card PATH        a card image made for this firmware, with a project in --slot
                       (or $DRUMBOY_SIM_MCP_TEST_CARD). It is never written to: the simulator
                       runs on throwaway copies.
    --old-card PATH    a card for an older firmware (no System/Image/*.bmp), to check the
                       plain-words boot error (or $DRUMBOY_SIM_MCP_TEST_OLD_CARD); skipped without it
    --binary PATH      the DrumboySim program (or $DRUMBOY_SIM_BIN, else the build folder)
    --slot N           FILE slot that holds a project with notes (default 11)
    --empty-slot N     FILE slot that holds nothing (default 99)
    --only TEXT        run only the tests whose name contains TEXT
    --python PATH      Python that runs the server (default: the one running this script)

Everything runs hidden and silent. Each simulator the tests start is checked to be gone at the
end, by its process id; other simulators on the machine are left alone. Standard library only.
"""

import argparse
import base64
import json
import os
import queue
import shutil
import signal
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
SERVER = os.path.join(HERE, "drumboy_sim_mcp.py")
EXPECTED_TOOLS = ["start", "stop", "restart", "status", "screen", "press", "turn", "sequence", "state",
                  "warnings", "load_project", "play", "stop_playback", "record", "gamepad"]

OPTIONS = None
STARTED_PIDS = []            # Every simulator the tests started
RUN_DIRS = []                # ...and its temporary folder
WORK = None                  # Scratch folder for files the tests ask the server to write


class Skip(Exception):
    pass


class Server:
    """The server as a child process, with one line of JSON per message in both directions."""

    def __init__(self, env=None):
        full = dict(os.environ)
        full.pop("DRUMBOY_SIM_CARD", None)
        full.pop("DRUMBOY_SIM_DATA", None)
        full["DRUMBOY_SIM_MCP_OUT"] = WORK
        if OPTIONS.binary:
            full["DRUMBOY_SIM_BIN"] = OPTIONS.binary
        full.update(env or {})
        self.stderr = tempfile.TemporaryFile()
        self.proc = subprocess.Popen([OPTIONS.python, SERVER], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                     stderr=self.stderr, env=full)
        self.lines = queue.Queue()
        self.raw = []
        self.next_id = 0
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.proc.stdout:
            self.raw.append(line)
            self.lines.put(line)
        self.lines.put(None)

    def write(self, text):
        self.proc.stdin.write(text.encode("utf-8") + b"\n")
        self.proc.stdin.flush()

    def read(self, timeout=10.0):
        try:
            line = self.lines.get(timeout=timeout)
        except queue.Empty:
            raise AssertionError("no answer from the server within %d s" % timeout)
        if line is None:
            raise AssertionError("the server closed its output")
        return json.loads(line.decode("utf-8"))

    def request(self, method, params=None, timeout=10.0):
        self.next_id += 1
        message = {"jsonrpc": "2.0", "id": self.next_id, "method": method}
        if params is not None:
            message["params"] = params
        self.write(json.dumps(message))
        answer = self.read(timeout)
        assert answer.get("id") == self.next_id, "answer to another request: %r" % answer
        assert answer.get("jsonrpc") == "2.0"
        return answer

    def initialize(self):
        answer = self.request("initialize", {"protocolVersion": "2025-11-25", "capabilities": {},
                                             "clientInfo": {"name": "test_mcp", "version": "1"}})
        self.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}))
        return answer

    def call(self, name, arguments=None, timeout=60.0):
        """tools/call. Returns (is_error, first text block parsed as JSON if it is JSON, all blocks)."""
        answer = self.request("tools/call", {"name": name, "arguments": arguments or {}}, timeout)
        assert "result" in answer, "tools/call %s failed at the protocol level: %r" % (name, answer)
        blocks = answer["result"]["content"]
        assert blocks and blocks[0]["type"] == "text", "first block is not text: %r" % blocks[:1]
        text = blocks[0]["text"]
        try:
            value = json.loads(text)
        except ValueError:
            value = text
        return answer["result"]["isError"], value, blocks

    def ok(self, name, arguments=None, timeout=60.0):
        is_error, value, blocks = self.call(name, arguments, timeout)
        assert not is_error, "%s failed: %s" % (name, value)
        return value, blocks

    def error(self, name, arguments=None, timeout=60.0):
        is_error, value, blocks = self.call(name, arguments, timeout)
        assert is_error, "%s should have failed, got: %s" % (name, value)
        return value if isinstance(value, str) else json.dumps(value), blocks

    def close(self, timeout=30.0):
        """Closes stdin, as a client does when it is done, and returns the exit code."""
        try:
            self.proc.stdin.close()
        except Exception:
            pass
        try:
            return self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            raise AssertionError("the server did not exit within %d s of its stdin closing" % timeout)

    def log(self):
        self.stderr.seek(0)
        return self.stderr.read().decode("utf-8", "replace")


def png_check(data):
    """Size of a PNG after checking every chunk's CRC and unpacking all of its pixels."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n", "not a PNG file"
    pos, idat, size, ended = 8, [], None, False
    while pos < len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        crc = struct.unpack(">I", data[pos + 8 + length:pos + 12 + length])[0]
        assert zlib.crc32(kind + body) & 0xFFFFFFFF == crc, "bad CRC in PNG chunk %r" % kind
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
            channels = {0: 1, 2: 3, 4: 2, 6: 4}[colour]
            size = (width, height, channels * depth // 8)
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            ended = True
    assert size and ended, "PNG without IHDR or IEND"
    pixels = zlib.decompress(b"".join(idat))
    assert len(pixels) == size[1] * (size[0] * size[2] + 1), "PNG pixel data has the wrong length"
    return size[0], size[1]


def image_of(blocks):
    images = [b for b in blocks if b["type"] == "image"]
    assert len(images) == 1, "expected one image block, got %d" % len(images)
    assert images[0]["mimeType"] == "image/png"
    return base64.b64decode(images[0]["data"], validate=True)


def is_simulator(pid):
    """True while this pid is a running DrumboySim (a reused pid of another program does not count)."""
    out = subprocess.run(["ps", "-o", "stat=,comm=", "-p", str(pid)], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, universal_newlines=True).stdout.strip()
    return bool(out) and not out.startswith("Z") and "DrumboySim" in out


def wait_gone(pid, seconds):
    deadline = time.time() + seconds
    while time.time() < deadline:
        if not is_simulator(pid):
            return True
        time.sleep(0.2)
    return not is_simulator(pid)


def need_card():
    if not OPTIONS.card:
        raise Skip("no card image given (--card)")
    return OPTIONS.card


def start(server, **arguments):
    arguments.setdefault("card", need_card())
    value, blocks = server.ok("start", arguments, timeout=120.0)
    STARTED_PIDS.append(value["pid"])
    RUN_DIRS.append(os.path.dirname(value["socket"]))
    return value, blocks


# One server and one simulator shared by the tests that only look and play.
SHARED = {"server": None, "pid": None}


def shared():
    if SHARED["server"] is None:
        need_card()
        server = Server()
        server.initialize()
        value, _ = start(server)
        SHARED["server"], SHARED["pid"] = server, value["pid"]
    return SHARED["server"]


def close_shared():
    server, SHARED["server"] = SHARED["server"], None
    if server is not None:
        server.close()


def menu(server):
    return server.ok("state", {"field": "menu"})[0]["menu"]


# ---------------------------------------------------------------------------------------------
# Protocol, no simulator needed
# ---------------------------------------------------------------------------------------------

def test_initialize_echoes_version():
    server = Server()
    try:
        result = server.request("initialize", {"protocolVersion": "2025-06-18", "capabilities": {},
                                               "clientInfo": {"name": "t", "version": "1"}})["result"]
        assert result["protocolVersion"] == "2025-06-18"
        assert result["serverInfo"]["name"] == "drumboy-sim" and result["serverInfo"]["version"]
        assert "tools" in result["capabilities"]
        assert "start" in result["instructions"]
    finally:
        server.close()


def test_initialize_unknown_version():
    server = Server()
    try:
        result = server.request("initialize", {"protocolVersion": "1999-01-01", "capabilities": {},
                                               "clientInfo": {"name": "t", "version": "1"}})["result"]
        assert result["protocolVersion"] == "2025-11-25"
    finally:
        server.close()


def test_notification_gets_no_reply_and_ping():
    server = Server()
    try:
        server.initialize()                                  # Sends notifications/initialized
        server.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 99}}))
        answer = server.request("ping")                      # The next line must be the ping's answer
        assert answer["result"] == {}
    finally:
        server.close()


def test_tools_list():
    server = Server()
    try:
        server.initialize()
        tools = server.request("tools/list")["result"]["tools"]
        assert [t["name"] for t in tools] == EXPECTED_TOOLS, [t["name"] for t in tools]
        for tool in tools:
            assert len(tool["description"]) > 60, "thin description: " + tool["name"]
            schema = tool["inputSchema"]
            assert schema["type"] == "object" and isinstance(schema["properties"], dict)
            for name in schema.get("required", []):
                assert name in schema["properties"]
            for name, prop in schema["properties"].items():
                assert prop.get("description"), "%s.%s has no description" % (tool["name"], name)
            assert set(tool) <= {"name", "title", "description", "inputSchema", "annotations"}, sorted(tool)
        press = [t for t in tools if t["name"] == "press"][0]
        assert "PLAYSTOP" in press["description"] and "LAYER_9" in press["description"]
    finally:
        server.close()


def test_unknown_method():
    server = Server()
    try:
        server.initialize()
        for method in ("server/discover", "resources/list", "no/such"):
            answer = server.request(method, {})
            assert answer["error"]["code"] == -32601, answer
    finally:
        server.close()


def test_unknown_tool():
    server = Server()
    try:
        server.initialize()
        answer = server.request("tools/call", {"name": "explode", "arguments": {}})
        assert answer["error"]["code"] == -32602 and "explode" in answer["error"]["message"]
    finally:
        server.close()


def test_bad_json_and_batch():
    server = Server()
    try:
        server.initialize()
        server.write("{this is not json")
        answer = server.read()
        assert answer["error"]["code"] == -32700 and answer["id"] is None
        server.write(json.dumps([{"jsonrpc": "2.0", "id": 1, "method": "ping"}]))
        assert server.read()["error"]["code"] == -32600
        assert server.request("ping")["result"] == {}        # Still alive
    finally:
        server.close()


def test_tools_before_start():
    server = Server()
    try:
        server.initialize()
        for name, arguments in (("screen", {}), ("press", {"keys": "RHYTHM"}), ("state", {}), ("play", {}),
                                ("restart", {}), ("record", {"ms": 200})):
            text, _ = server.error(name, arguments)
            assert "not running" in text and "start" in text, text
        value, _ = server.ok("status")
        assert value["running"] is False
        value, _ = server.ok("stop")
        assert "No simulator" in value
    finally:
        server.close()


def test_bad_arguments():
    server = Server()
    try:
        server.initialize()
        cases = (("press", {}, "missing argument `keys`"),
                 ("press", {"keys": "RHYTHM", "speed": 3}, "unknown argument `speed`"),
                 ("turn", {"encoder": 9, "detents": 1}, "at most 7"),
                 ("turn", {"encoder": "0", "detents": 1}, "must be a number"),
                 ("load_project", {"slot": 0}, "at least 1"),
                 ("record", {"ms": 999999}, "at most 60000"),
                 ("sequence", {"commands": []}, "must not be empty"),
                 ("start", {"window": "yes"}, "true or false"))
        for name, arguments, expected in cases:
            text, _ = server.error(name, arguments)
            assert expected in text, "%s: %s" % (name, text)
    finally:
        server.close()


def test_start_missing_card_and_binary():
    server = Server()
    try:
        server.initialize()
        missing = os.path.join(WORK, "no-such-card.img")
        text, _ = server.error("start", {"card": missing})
        if "binary not found" not in text:                   # The binary is checked first
            assert "Card image not found" in text and missing in text, text
        text, _ = server.error("start", {"card": missing, "binary": os.path.join(WORK, "NoSim")})
        assert "binary not found" in text and "NoSim" in text, text
        assert server.ok("status")[0]["running"] is False
    finally:
        server.close()


def test_owner_card_is_protected():
    # A name that does not exist: if the refusal ever broke, the start would fail on the missing
    # file instead of opening one of the owner's cards for writing.
    card = os.path.expanduser("~/Library/Application Support/DrumboySim/mcp-test-does-not-exist.img")
    server = Server()
    try:
        server.initialize()
        text, _ = server.error("start", {"card": card, "keep_changes": True})
        assert text.startswith("Refused") and "confirm_owner_card" in text, text
        text, _ = server.error("start", {"card": card, "keep_changes": True, "confirm_owner_card": True})
        assert "not found" in text and "Refused" not in text, text      # Past the guard, stopped by the missing file
        text, _ = server.error("start", {"card": card})                 # Without keep_changes: no refusal
        assert "not found" in text and "Refused" not in text, text
    finally:
        server.close()
    other = tempfile.mkdtemp(prefix="mcp-data-", dir=WORK)   # The folder named by DRUMBOY_SIM_DATA is protected too
    server = Server(env={"DRUMBOY_SIM_DATA": other})
    try:
        server.initialize()
        text, _ = server.error("start", {"keep_changes": True})
        assert text.startswith("Refused") and other in text, text
    finally:
        server.close()


def test_stdout_is_only_protocol_and_exit_on_eof():
    server = Server()
    server.initialize()
    server.request("tools/list")
    server.error("screen")
    server.write("garbage")
    server.read()
    began = time.time()
    code = server.close(timeout=10.0)
    assert code == 0, "exit code %r\n%s" % (code, server.log())
    assert time.time() - began < 5.0, "slow to exit after stdin closed"
    time.sleep(0.2)
    assert len(server.raw) == 4
    for line in server.raw:
        message = json.loads(line.decode("utf-8"))
        assert message["jsonrpc"] == "2.0" and ("result" in message or "error" in message)
    assert "ready" in server.log()                           # The log went to stderr


# ---------------------------------------------------------------------------------------------
# With a simulator
# ---------------------------------------------------------------------------------------------

def test_start_boots_and_shows_the_screen():
    server = Server()
    server.initialize()
    value, blocks = start(server)
    SHARED["server"], SHARED["pid"] = server, value["pid"]
    assert value["running"] is True and is_simulator(value["pid"])
    assert value["menu"] not in (None, "INIT"), value["menu"]
    assert value["window"] is False and "thrown away" in value["card_changes"]
    assert os.path.samefile(value["card"], OPTIONS.card)
    assert png_check(image_of(blocks)) == (960, 540)
    command = subprocess.run(["ps", "-o", "command=", "-p", str(value["pid"])], stdout=subprocess.PIPE,
                             universal_newlines=True).stdout
    assert "--headless" in command and "--card-copy" in command, command


def test_start_twice_is_refused():
    server = shared()
    text, _ = server.error("start", {"card": OPTIONS.card})
    assert "already running" in text and str(SHARED["pid"]) in text, text
    assert is_simulator(SHARED["pid"])


def test_status():
    server = shared()
    value, _ = server.ok("status")
    assert value["running"] is True and value["pid"] == SHARED["pid"]
    assert os.path.exists(value["socket"]) and os.path.isfile(value["card"])
    assert value["uptime_ms"] > 0


def test_screen_is_a_valid_png():
    server = shared()
    value, blocks = server.ok("screen")
    data = image_of(blocks)
    assert png_check(data) == (960, 540)
    assert value["menu"] == menu(server) and "960x540" in value["image"]
    assert len(set(data[2000:6000])) > 8, "the picture looks empty"


def test_screen_save_to():
    server = shared()
    target = os.path.join(WORK, "screen.png")
    value, blocks = server.ok("screen", {"save_to": target})
    assert value["saved_to"] == target
    with open(target, "rb") as f:
        assert png_check(f.read()) == (960, 540)
    text, _ = server.error("screen", {"save_to": target})
    assert "already exists" in text, text
    text, _ = server.error("screen", {"save_to": os.path.join(WORK, "screen.jpg")})
    assert ".png" in text, text


def test_panel_needs_a_window():
    server = shared()
    text, _ = server.error("screen", {"panel": True})
    assert "no window" in text, text                         # The simulator's own words


def test_press_changes_the_menu():
    server = shared()
    server.ok("press", {"keys": "CENTER"})
    before = menu(server)
    value, blocks = server.ok("press", {"keys": "RHYTHM", "screenshot": True})
    assert value["menu"] == "RHYTHM" and before != "RHYTHM", (before, value)
    assert menu(server) == "RHYTHM"
    assert png_check(image_of(blocks)) == (960, 540)
    value, _ = server.ok("press", {"keys": "mixer"})         # Lower case is accepted
    assert value["menu"] == "MIXER", value


def test_press_unknown_key():
    server = shared()
    text, _ = server.error("press", {"keys": "NOPE"})
    assert "unknown key NOPE" in text, text
    text, _ = server.error("press", {"keys": "RHYTHM; quit"})
    assert "Key names" in text, text
    assert is_simulator(SHARED["pid"])


def test_press_times_moves_the_cursor():
    server = shared()
    server.ok("press", {"keys": "FILE"})
    first, blocks_a = server.ok("screen")
    server.ok("press", {"keys": "DOWN", "times": 3})
    second, blocks_b = server.ok("screen")
    assert first["menu"] == "FILE" and second["menu"] == "FILE"
    assert image_of(blocks_a) != image_of(blocks_b), "three presses of DOWN changed nothing on the FILE screen"
    server.ok("press", {"keys": "UP", "times": 3})


def test_turn():
    server = shared()
    server.ok("press", {"keys": "MIXER"})
    _, before = server.ok("screen")
    value, _ = server.ok("turn", {"encoder": 0, "detents": -5})
    assert value["encoder"] == 0 and value["detents"] == -5 and value["menu"] == "MIXER"
    _, after = server.ok("screen")
    assert image_of(before) != image_of(after), "turning knob 0 changed nothing on the MIXER screen"
    server.ok("turn", {"encoder": 0, "detents": 5})


def test_sequence():
    server = shared()
    value, blocks = server.ok("sequence", {"commands": ["press RHYTHM", "wait-menu RHYTHM 3000", "get menu",
                                                         "expect menu == RHYTHM", "keys"], "screenshot": True})
    replies = [r["reply"] for r in value["replies"]]
    assert value["sent"] == 5 and value["failed"] is False
    assert replies[0] == "ok" and replies[2] == "ok RHYTHM" and "PLAYSTOP" in replies[4], replies
    assert png_check(image_of(blocks)) == (960, 540)


def test_sequence_error_is_the_simulators_text():
    server = shared()
    text, blocks = server.error("sequence", {"commands": ["get menu", "frobnicate", "get tempo"]})
    assert "unknown command frobnicate" in text, text
    detail = json.loads(blocks[1]["text"])
    assert detail["sent"] == 2 and detail["of"] == 3 and detail["replies"][0]["reply"].startswith("ok")
    is_error, _, blocks = server.call("sequence", {"commands": ["frobnicate", "get tempo"], "stop_on_error": False})
    assert is_error and json.loads(blocks[1]["text"])["sent"] == 2
    text, _ = server.error("sequence", {"commands": ["expect play == 7"]})
    assert "expected play == 7" in text, text


def test_sequence_refuses_quit_and_paths():
    server = shared()
    for command in ("quit", "restart", "screenshot /tmp/x.png", "record ../x.wav 100"):
        text, _ = server.error("sequence", {"commands": ["get menu", command]})
        assert "sequence" in text, text
    assert is_simulator(SHARED["pid"])


def test_state():
    server = shared()
    value, _ = server.ok("state")
    for field in ("menu", "play", "alert", "tempo", "uptime_ms", "lcd.checksum"):
        assert field in value, "state has no %s" % field
    one, _ = server.ok("state", {"field": "tempo"})
    assert str(one["tempo"]) == str(value["tempo"])
    text, _ = server.error("state", {"field": "nope"})
    assert "unknown field" in text, text


def test_warnings():
    server = shared()
    value, _ = server.ok("warnings")
    assert value["count"] == len(value["warnings"]), value
    assert value["count"] == 0, "the firmware reported warnings: %r" % value["warnings"]


def test_load_project_and_play():
    server = shared()
    value, blocks = server.ok("load_project", {"slot": OPTIONS.slot, "play": True}, timeout=120.0)
    assert value["loaded_slot"] == OPTIONS.slot and str(value["play"]) == "1", value
    assert value["notes"] == [] or "stopped" in value["notes"][0], value["notes"]      # Slot read from the screen
    assert max(value["level"]["peak_dbfs"]) > -60.0 and value["level"]["silent"] is False, value["level"]
    assert int(value["tempo"]) > 0
    assert png_check(image_of(blocks)) == (960, 540)


def test_play_when_already_playing():
    server = shared()
    if server.ok("state", {"field": "play"})[0]["play"] != "1":
        server.ok("load_project", {"slot": OPTIONS.slot, "play": True}, timeout=120.0)
    value, _ = server.ok("play", {"listen_ms": 500})
    assert value["was_already_playing"] is True and str(value["play"]) == "1"
    assert max(value["level"]["peak_dbfs"]) > -60.0, value["level"]


def test_record_wav():
    server = shared()
    if server.ok("state", {"field": "play"})[0]["play"] != "1":
        server.ok("load_project", {"slot": OPTIONS.slot, "play": True}, timeout=120.0)
    value, _ = server.ok("record", {"ms": 800})
    assert os.path.dirname(value["wav"]) == WORK, value["wav"]
    with open(value["wav"], "rb") as f:
        head = f.read(12)
    assert head[:4] == b"RIFF" and head[8:] == b"WAVE"
    assert value["channels"] == 2 and value["sample_rate"] == 44100
    assert 0.5 < value["seconds"] < 1.5, value["seconds"]
    assert max(value["peak_dbfs"]) > -60.0 and value["silent"] is False, value
    target = os.path.join(WORK, "take.wav")
    value, _ = server.ok("record", {"ms": 300, "save_to": target})
    assert value["wav"] == target and os.path.getsize(target) > 44


def test_stop_playback_goes_silent():
    server = shared()
    if server.ok("state", {"field": "play"})[0]["play"] != "1":
        server.ok("load_project", {"slot": OPTIONS.slot, "play": True}, timeout=120.0)
    value, _ = server.ok("stop_playback")
    assert value["was_playing"] is True and str(value["play"]) == "0", value
    time.sleep(1.5)                                          # Let the last notes ring out
    value, _ = server.ok("sequence", {"commands": ["wait 1500", "level 400"]})
    words = value["replies"][1]["reply"].split()
    assert float(words[2]) < -60.0 and float(words[3]) < -60.0, words
    value, _ = server.ok("stop_playback")
    assert value["was_playing"] is False


def test_load_project_empty_slot():
    server = shared()
    text, blocks = server.error("load_project", {"slot": OPTIONS.empty_slot}, timeout=120.0)
    assert "empty" in text and str(OPTIONS.empty_slot) in text, text
    assert png_check(image_of(blocks)) == (960, 540)
    assert server.ok("state", {"field": "alert"})[0]["alert"] == "0"


def test_load_project_twice_keeps_track_of_the_slot():
    server = shared()
    value, _ = server.ok("load_project", {"slot": OPTIONS.slot, "screenshot": False}, timeout=120.0)
    tempo = value["tempo"]
    server.ok("press", {"keys": "MIXER"})                    # Leave the FILE menu, come back from elsewhere
    value, blocks = server.ok("load_project", {"slot": OPTIONS.slot, "screenshot": False}, timeout=120.0)
    assert value["loaded_slot"] == OPTIONS.slot and value["tempo"] == tempo and len(blocks) == 1
    assert str(value["play"]) == "0"


def test_gamepad_passes_through():
    server = shared()
    value, _ = server.ok("gamepad", {"command": "status"})
    assert "pads=" in value["reply"], value
    value, _ = server.ok("gamepad", {"command": "buttons"})
    assert value["reply"] and value["reply"] != "ok", value
    text, _ = server.error("gamepad", {"command": "press no_such_button"})
    assert "simulator:" in text, text


def test_restart_keeps_the_process():
    server = shared()
    server.ok("press", {"keys": "MIXER"})
    before = server.ok("state", {"field": "uptime_ms"})[0]["uptime_ms"]
    value, blocks = server.ok("restart", timeout=120.0)
    assert value["pid"] == SHARED["pid"] and is_simulator(SHARED["pid"])
    assert value["menu"] not in ("INIT", "MIXER"), value["menu"]
    assert int(value["uptime_ms"]) < int(before) or int(value["uptime_ms"]) < 60000
    assert png_check(image_of(blocks)) == (960, 540)
    assert menu(server) == value["menu"]


def test_stop_removes_process_and_files():
    server = shared()
    pid = SHARED["pid"]
    run_dir = os.path.dirname(server.ok("status")[0]["socket"])
    assert os.path.isdir(run_dir) and any(n.startswith("drumboy-card-") for n in os.listdir(run_dir)), \
        "the card copy is not in the simulator's own temporary folder"
    value, _ = server.ok("stop")
    assert "stopped" in value
    assert not is_simulator(pid), "the simulator is still running after stop"
    assert not os.path.exists(run_dir), "temporary folder left behind: " + run_dir
    assert server.ok("status")[0]["running"] is False
    assert "No simulator" in server.ok("stop")[0]
    close_shared()


def lifetime(action, wait_seconds, expect_code=None):
    """Starts a simulator, ends the server in some way and checks the simulator went with it."""
    server = Server()
    server.initialize()
    value, _ = start(server)
    pid, run_dir = value["pid"], os.path.dirname(value["socket"])
    assert is_simulator(pid)
    code = action(server)
    assert wait_gone(pid, wait_seconds), "the simulator (pid %d) outlived the server" % pid
    deadline = time.time() + 10
    while os.path.exists(run_dir) and time.time() < deadline:
        time.sleep(0.2)
    assert not os.path.exists(run_dir), "temporary folder left behind: " + run_dir
    if expect_code is not None:
        assert code == expect_code, "server exit code %r" % code


def test_stdin_close_stops_the_simulator():
    lifetime(lambda server: server.close(), 2.0, expect_code=0)


def test_stdin_close_during_a_call_stops_the_simulator():
    def action(server):
        server.write(json.dumps({"jsonrpc": "2.0", "id": 77, "method": "tools/call",
                                 "params": {"name": "sequence", "arguments": {"commands": ["wait 60000"]}}}))
        time.sleep(0.5)
        return server.close(timeout=25.0)                    # The call is cut short after a grace period
    lifetime(action, 2.0)


def test_sigterm_stops_the_simulator():
    def action(server):
        server.proc.send_signal(signal.SIGTERM)
        return server.proc.wait(timeout=20)
    lifetime(action, 2.0, expect_code=0)


def test_sigkill_stops_the_simulator():
    def action(server):
        server.proc.kill()                                   # No chance to clean up: the watchdog does it
        return server.proc.wait(timeout=5)
    lifetime(action, 12.0)


def test_old_card_says_why():
    if not OPTIONS.old_card:
        raise Skip("no old card image given (--old-card)")
    need_card()
    server = Server()
    try:
        server.initialize()
        began = time.time()
        text, blocks = server.error("start", {"card": OPTIONS.old_card}, timeout=120.0)
        assert "did not finish booting" in text and "System/Image" in text, text
        assert time.time() - began < 60, "took as long as a plain timeout"
        assert png_check(image_of(blocks)) == (960, 540)
        assert server.ok("status")[0]["running"] is False
        leftovers = subprocess.run(["pgrep", "-P", str(server.proc.pid), "DrumboySim"], stdout=subprocess.PIPE,
                                   universal_newlines=True).stdout.split()
        assert not leftovers, "a simulator is still running: %r" % leftovers
    finally:
        server.close()


def test_keep_changes_runs_on_the_image_itself():
    need_card()
    copy = os.path.join(WORK, "keep.img")
    if subprocess.run(["cp", "-c", OPTIONS.card, copy], stderr=subprocess.DEVNULL).returncode != 0:
        raise Skip("this disk cannot make a free copy of the card (cp -c)")
    server = Server()
    try:
        server.initialize()
        value, _ = start(server, card=copy, keep_changes=True)
        assert "card image itself" in value["card_changes"]
        run_dir = os.path.dirname(value["socket"])
        assert not any(n.startswith("drumboy-card-") for n in os.listdir(run_dir)), os.listdir(run_dir)
        command = subprocess.run(["ps", "-o", "command=", "-p", str(value["pid"])], stdout=subprocess.PIPE,
                                 universal_newlines=True).stdout
        assert "--card-copy" not in command, command
        server.ok("stop")
        assert not is_simulator(value["pid"])
    finally:
        server.close()
        if os.path.exists(copy):
            os.unlink(copy)


def test_nothing_left_behind():
    close_shared()
    alive = [pid for pid in STARTED_PIDS if is_simulator(pid)]
    assert not alive, "simulators still running: %r" % alive
    left = [d for d in RUN_DIRS if os.path.exists(d)]
    assert not left, "temporary folders left behind: %r" % left
    if OPTIONS.card and not OPTIONS.only:
        assert len(STARTED_PIDS) >= 5, "expected at least five simulator runs, saw %d" % len(STARTED_PIDS)


PROTOCOL_TESTS = [
    test_initialize_echoes_version, test_initialize_unknown_version, test_notification_gets_no_reply_and_ping,
    test_tools_list, test_unknown_method, test_unknown_tool, test_bad_json_and_batch, test_tools_before_start,
    test_bad_arguments, test_start_missing_card_and_binary, test_owner_card_is_protected,
    test_stdout_is_only_protocol_and_exit_on_eof,
]
SIMULATOR_TESTS = [
    test_start_boots_and_shows_the_screen, test_start_twice_is_refused, test_status, test_screen_is_a_valid_png,
    test_screen_save_to, test_panel_needs_a_window, test_press_changes_the_menu, test_press_unknown_key,
    test_press_times_moves_the_cursor, test_turn, test_sequence, test_sequence_error_is_the_simulators_text,
    test_sequence_refuses_quit_and_paths, test_state, test_warnings, test_load_project_and_play,
    test_play_when_already_playing, test_record_wav, test_stop_playback_goes_silent, test_load_project_empty_slot,
    test_load_project_twice_keeps_track_of_the_slot, test_gamepad_passes_through, test_restart_keeps_the_process,
    test_stop_removes_process_and_files, test_stdin_close_stops_the_simulator,
    test_stdin_close_during_a_call_stops_the_simulator, test_sigterm_stops_the_simulator,
    test_sigkill_stops_the_simulator, test_old_card_says_why, test_keep_changes_runs_on_the_image_itself,
    test_nothing_left_behind,
]


def main():
    global OPTIONS, WORK
    parser = argparse.ArgumentParser(description="Tests for the Drumboy Pro simulator MCP server.")
    parser.add_argument("--quick", action="store_true", help="protocol tests only, no simulator")
    parser.add_argument("--card", default=os.environ.get("DRUMBOY_SIM_MCP_TEST_CARD"))
    parser.add_argument("--old-card", default=os.environ.get("DRUMBOY_SIM_MCP_TEST_OLD_CARD"))
    parser.add_argument("--binary", default=os.environ.get("DRUMBOY_SIM_BIN"))
    parser.add_argument("--slot", type=int, default=11)
    parser.add_argument("--empty-slot", type=int, default=99)
    parser.add_argument("--only", default="")
    parser.add_argument("--python", default=sys.executable)
    OPTIONS = parser.parse_args()
    for name in ("card", "old_card", "binary"):
        if getattr(OPTIONS, name):
            setattr(OPTIONS, name, os.path.abspath(os.path.expanduser(getattr(OPTIONS, name))))
    if OPTIONS.card and not os.path.isfile(OPTIONS.card):
        parser.error("card image not found: " + OPTIONS.card)

    tests = PROTOCOL_TESTS + ([] if OPTIONS.quick else SIMULATOR_TESTS)
    if OPTIONS.only:
        tests = [t for t in tests if OPTIONS.only in t.__name__ or t is test_nothing_left_behind]
    WORK = tempfile.mkdtemp(prefix="dbsim-test-")
    version = subprocess.run([OPTIONS.python, "-c", "import sys; print(sys.version.split()[0])"],
                             stdout=subprocess.PIPE, universal_newlines=True).stdout.strip()
    print("server on python %s, %d tests%s" % (version, len(tests), "" if OPTIONS.card or OPTIONS.quick
                                               else " (no --card: simulator tests will be skipped)"))
    passed, failed, skipped = 0, [], []
    began = time.time()
    try:
        for test in tests:
            name = test.__name__[5:]
            start_time = time.time()
            try:
                test()
            except Skip as e:
                skipped.append(name)
                print("SKIP  %-52s %s" % (name, e))
                continue
            except Exception as e:
                failed.append(name)
                print("FAIL  %-52s %s: %s" % (name, type(e).__name__, str(e)[:600]))
                if test in PROTOCOL_TESTS or SHARED["server"] is None:
                    continue
                if SHARED["server"].proc.poll() is not None:  # The shared server died: start afresh
                    SHARED["server"] = None
                continue
            passed += 1
            print("ok    %-52s %.1f s" % (name, time.time() - start_time))
            sys.stdout.flush()
    finally:
        close_shared()
        for pid in STARTED_PIDS:                             # Never leave one running, even after a failure
            if is_simulator(pid):
                print("stopping leftover simulator %d" % pid)
                try:
                    os.kill(pid, signal.SIGTERM)
                except OSError:
                    pass
        shutil.rmtree(WORK, ignore_errors=True)
    print("\n%d passed, %d failed, %d skipped, %d in total, %.0f s"
          % (passed, len(failed), len(skipped), len(tests), time.time() - began))
    if failed:
        print("failed: " + ", ".join(failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
