#!/usr/bin/env python3
"""MCP server for the Drumboy Pro simulator.

Speaks the Model Context Protocol over stdin/stdout (JSON-RPC 2.0, one message per line) and
drives DrumboySim through its control socket (Simulator/README.md, "Interactive" and "Commands").
Standard library only: runs on the stock /usr/bin/python3 (3.9) and on newer Pythons.

    python3 drumboy_sim_mcp.py            # normally started by an MCP client, not by hand

Environment:
    DRUMBOY_SIM_BIN       simulator binary, default <firmware>/build/Simulator/Simulator/DrumboySim
    DRUMBOY_SIM_CARD      default card image, else $DRUMBOY_SIM_DATA/drumboy.img
    DRUMBOY_SIM_DATA      card images folder, default ~/Library/Application Support/DrumboySim
    DRUMBOY_SIM_MCP_OUT   folder for recordings, default <system temp>/drumboy-sim-mcp
    DRUMBOY_SIM_MCP_LOG   append the server log to this file (it always goes to stderr)

Nothing but protocol messages is written to stdout. The server starts at most one simulator, and
stops it on `stop`, when stdin closes, on SIGTERM/SIGINT/SIGHUP and on its own exit. A small helper
process stops it even when the server itself is killed outright.
"""

import base64
import json
import math
import os
import queue
import re
import shutil
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zlib
from array import array

SERVER_NAME = "drumboy-sim"
SERVER_TITLE = "Drumboy Pro simulator"
SERVER_VERSION = "0.1.0"
PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05"]  # Newest first

HERE = os.path.dirname(os.path.abspath(__file__))
FIRMWARE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))        # .../Drumboy-Pro-App-H723
DEFAULT_BINARY = os.path.join(FIRMWARE_DIR, "build", "Simulator", "Simulator", "DrumboySim")
OWNER_DATA_DIR = os.path.expanduser("~/Library/Application Support/DrumboySim")

BOOT_STALL_S = 12.0          # Same picture for this long while still in INIT = the boot is stuck
EOF_GRACE_S = 10.0           # After stdin closes, a tool call still running gets this long
SLOT_COUNT = 100             # FILE menu slots FILE_001..FILE_100, the cursor wraps around
SILENCE_DB = -90.0
MAX_RECORD_MS = 60000
MAX_SEQUENCE = 200

KEYS = ("RESET PLAYSTOP REC ADD UP CLEAR LEFT CENTER RIGHT COPY DOWN PASTE MUTE FILL STYLE SONG FILE "
        "DRUMKIT MIXER RHYTHM METRONOME IO FILTER_0 FILTER_1 EQ EFFECT_0 EFFECT_1 REVERB LFO "
        "LAYER_INST LAYER_SONG KNOB LAYER_0 LAYER_1 LAYER_2 LAYER_3 LAYER_4 LAYER_5 LAYER_6 "
        "LAYER_7 LAYER_8 LAYER_9")
MENUS = ("INIT GLOBAL FILE DRUMKIT MIXER RHYTHM METRO IO FILTER_0 FILTER_1 EQ EFFECT_0 EFFECT_1 "
         "REVERB LFO LAYER_INST_0 LAYER_INST_1 LAYER_INST_2 LAYER_SONG TEST")


def log(message):
    line = "[drumboy-sim-mcp] %s\n" % message
    try:
        sys.stderr.write(line)
        sys.stderr.flush()
    except Exception:
        pass
    path = os.environ.get("DRUMBOY_SIM_MCP_LOG")
    if path:
        try:
            with open(path, "a") as f:
                f.write(time.strftime("%H:%M:%S ") + line)
        except Exception:
            pass


class SimError(Exception):
    """A tool error the caller should read: the text goes back with isError set."""

    def __init__(self, message, image=None):
        Exception.__init__(self, message)
        self.image = image               # Optional PNG bytes shown with the error


# ----------------------------------------------------------------------------------------------
# Control socket
# ----------------------------------------------------------------------------------------------

class Conn:
    """One connection to the simulator's control socket: a command per line, a reply per line."""

    def __init__(self, path, connect_timeout=5.0):
        deadline = time.time() + connect_timeout
        while True:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                s.connect(path)
                break
            except OSError as e:
                s.close()
                if time.time() >= deadline:
                    raise SimError("cannot reach the simulator's control socket (%s)" % e)
                time.sleep(0.1)
        self.sock = s
        self.buf = b""

    def send(self, line, timeout):
        """Returns the reply line, or None when the simulator closed the connection without one."""
        try:
            self.sock.settimeout(timeout)
            self.sock.sendall(line.encode("utf-8") + b"\n")
            while b"\n" not in self.buf:
                chunk = self.sock.recv(65536)
                if not chunk:
                    return None
                self.buf += chunk
        except socket.timeout:
            raise SimError("the simulator did not answer `%s` within %d s" % (line, timeout))
        except OSError as e:
            raise SimError("lost the simulator while sending `%s` (%s)" % (line, e))
        reply, _, self.buf = self.buf.partition(b"\n")
        return reply.decode("utf-8", "replace").strip()

    def close(self):
        try:
            self.sock.close()
        except Exception:
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def command_timeout(line):
    """Seconds to wait for a reply: the command's own waiting time plus a margin."""
    words = line.split()
    if not words:
        return 10.0
    name, args = words[0], words[1:]

    def num(index, default):
        try:
            return float(args[index])
        except (IndexError, ValueError):
            return float(default)

    extra = 0.0
    if name == "wait":
        extra = num(0, 0)
    elif name == "wait-ready":
        extra = num(0, 30000)
    elif name == "wait-menu":
        extra = num(1, 30000)
    elif name == "wait-stable":
        extra = num(1, 30000)
    elif name == "record":
        extra = num(1, 1000)
    elif name == "level":
        extra = num(0, 200)
    elif name in ("press", "gamepad"):
        numbers = [float(w) for w in args if re.match(r"^\d+$", w)]
        extra = numbers[-1] if numbers else 0
    return 10.0 + extra / 1000.0


# ----------------------------------------------------------------------------------------------
# Reading a few things from the simulator's own files
# ----------------------------------------------------------------------------------------------

def png_rows(data, row_count):
    """First rows of an 8-bit RGB PNG as bytearrays, or None if it is not one."""
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos, idat, width, height = 8, [], 0, 0
    while pos + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 12 + length
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
            if depth != 8 or colour != 2:
                return None
        elif kind == b"IDAT":
            idat.append(body)
        elif kind == b"IEND":
            break
    if not width or row_count > height:
        return None
    stride = width * 3
    raw = zlib.decompressobj().decompress(b"".join(idat), row_count * (stride + 1))
    if len(raw) < row_count * (stride + 1):
        return None
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(row_count):
        kind = raw[i]
        line = bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        if kind == 1:
            for x in range(3, stride):
                line[x] = (line[x] + line[x - 3]) & 255
        elif kind == 2:
            for x in range(stride):
                line[x] = (line[x] + prev[x]) & 255
        elif kind == 3:
            for x in range(stride):
                left = line[x - 3] if x >= 3 else 0
                line[x] = (line[x] + ((left + prev[x]) >> 1)) & 255
        elif kind == 4:
            for x in range(stride):
                a = line[x - 3] if x >= 3 else 0
                b = prev[x]
                c = prev[x - 3] if x >= 3 else 0
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[x] = (line[x] + (a if pa <= pb and pa <= pc else (b if pb <= pc else c))) & 255
        rows.append(line)
        prev = line
    return rows


def png_size(data):
    if data[:8] != b"\x89PNG\r\n\x1a\n" or data[12:16] != b"IHDR":
        return None
    return struct.unpack(">II", data[16:24])


# The FILE menu prints the slot under the cursor as "FILE_0NN" in its LOAD column, in a 7x9 pixel
# font: three digits at x = 441, 450 and 459, rows 75..83. Each digit below is its nine rows as hex.
# Measured on firmware 1.11-cy.9; on a screen laid out differently nothing matches and the caller
# falls back to counting its own key presses.
SLOT_DIGITS = {
    "3e414345495161413e": 0, "08182848080808087f": 1, "1e214102040810207f": 2,
    "3e4101010e0101413e": 3, "0103050911217f0101": 4, "7f4040407e0101413e": 5,
    "040810207e4141413e": 6, "7f0102040810204040": 7, "3e4141413e4141413e": 8,
    "3e4141413f02040810": 9,
}


def read_file_menu(png):
    """(cursor is in the LOAD column, slot number or None) read from a FILE menu screenshot."""
    try:
        rows = png_rows(png, 90)
        if rows is None or len(rows[0]) != 960 * 3:
            return (False, None)

        def lit(x, y):
            return max(rows[y][x * 3:x * 3 + 3]) > 100

        in_load = any(lit(x, y) for y in range(74, 85) for x in range(315, 335))
        digits = []
        for x0 in (441, 450, 459):
            key = "".join("%02x" % int("".join("1" if lit(x, y) else "0" for x in range(x0, x0 + 7)), 2)
                          for y in range(75, 84))
            if key not in SLOT_DIGITS:
                return (in_load, None)
            digits.append(SLOT_DIGITS[key])
        slot = digits[0] * 100 + digits[1] * 10 + digits[2]
        return (in_load, slot if 1 <= slot <= SLOT_COUNT else None)
    except Exception:
        return (False, None)


def wav_levels(path):
    """Peak and RMS in dBFS per channel of a PCM WAV file, as the simulator's `record` writes it."""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise SimError("the recording is not a WAV file: %s" % path)
    pos, fmt, pcm = 12, None, None
    while pos + 8 <= len(data):
        kind, length = struct.unpack("<4sI", data[pos:pos + 8])
        body = data[pos + 8:pos + 8 + length]
        pos += 8 + length + (length & 1)
        if kind == b"fmt ":
            fmt = struct.unpack("<HHIIHH", body[:16])
        elif kind == b"data":
            pcm = body
    if fmt is None or pcm is None:
        raise SimError("the recording has no audio data: %s" % path)
    _, channels, rate, _, _, bits = fmt
    code = {16: "h", 32: "i"}.get(bits)
    if code is None or array(code).itemsize * 8 != bits:
        return {"sample_rate": rate, "channels": channels, "bits": bits, "note": "levels not computed for this format"}
    samples = array(code)
    samples.frombytes(pcm[:len(pcm) - len(pcm) % (bits // 8)])
    if sys.byteorder != "little":
        samples.byteswap()
    full = float(1 << (bits - 1))
    peaks, rmss = [], []
    for ch in range(channels):
        part = samples[ch::channels]
        if not len(part):
            peaks.append(-200.0)
            rmss.append(-200.0)
            continue
        peak = max(max(part), -min(part)) / full
        mean = sum(x * x for x in part) / float(len(part)) / (full * full)
        peaks.append(round(20 * math.log10(peak), 1) if peak > 0 else -200.0)
        rmss.append(round(10 * math.log10(mean), 1) if mean > 0 else -200.0)
    return {"sample_rate": rate, "channels": channels, "bits": bits,
            "seconds": round(len(samples) / float(max(1, channels)) / rate, 3),
            "peak_dbfs": peaks, "rms_dbfs": rmss, "silent": max(peaks) <= SILENCE_DB}


def source_version():
    """Firmware version of the source tree this file sits in (the binary may be older), or None."""
    try:
        with open(os.path.join(FIRMWARE_DIR, "Core", "Library", "Global", "Global.h")) as f:
            text = f.read()
        major = re.search(r"kVersionMajor\s*=\s*(0x[0-9a-fA-F]+|\d+)", text)
        minor = re.search(r"kVersionMinor\s*=\s*(0x[0-9a-fA-F]+|\d+)", text)
        with open(os.path.join(FIRMWARE_DIR, "VERSION")) as f:
            build = f.read().strip()
        if not major or not minor:
            return None
        version = "%d.%02d" % (int(major.group(1), 0), int(minor.group(1), 0))
        return version + ("-" + build if build else "")
    except Exception:
        return None


def process_start(pid):
    """The start time `ps` reports for a pid: with the pid, it names one process and no other."""
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=5).stdout
        return out.strip()
    except Exception:
        return ""


# Runs as a separate process next to each simulator. It waits for its stdin to close, which happens
# when the server exits for any reason (kill -9 included), then stops that one simulator: the pid
# is used only while `ps` still reports the start time recorded at launch.
REAPER = r"""
import os, shutil, signal, socket, subprocess, sys, time
pid, started, run_dir, sock_path = int(sys.argv[1]), sys.argv[2], sys.argv[3], sys.argv[4]
try:
    sys.stdin.buffer.read()
except Exception:
    pass
def alive():
    try:
        out = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], stdout=subprocess.PIPE,
                             stderr=subprocess.DEVNULL, universal_newlines=True, timeout=5).stdout
    except Exception:
        return False
    return bool(started) and out.strip() == started
def wait(seconds):
    end = time.time() + seconds
    while time.time() < end and alive():
        time.sleep(0.1)
if alive():
    try:
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(1.0)
        s.connect(sock_path)
        s.sendall(b"quit\n")
        s.close()
    except Exception:
        pass
    wait(2.0)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        if alive():
            try:
                os.kill(pid, sig)
            except Exception:
                pass
            wait(2.0)
if os.path.basename(run_dir).startswith("dbsim-"):
    shutil.rmtree(run_dir, ignore_errors=True)
"""


# ----------------------------------------------------------------------------------------------
# The simulator process
# ----------------------------------------------------------------------------------------------

class Simulator:
    def __init__(self):
        self.proc = None
        self.reaper = None
        self.run_dir = None
        self.sock = None
        self.info = {}
        self.slot_cursor = None          # FILE menu slot, when known from our own key presses
        self.counter = 0
        self.stop_lock = threading.Lock()

    # -- lifetime ------------------------------------------------------------------------------

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def require(self):
        if self.proc is None:
            raise SimError("The simulator is not running. Call `start` first.")
        if self.proc.poll() is not None:
            code = self.proc.returncode
            tail = self.log_tail()
            self.stop()
            raise SimError("The simulator stopped on its own (exit code %s). Call `start` to run it again.%s"
                           % (code, "\nIts last output:\n" + tail if tail else ""))

    def log_tail(self, lines=12):
        try:
            with open(os.path.join(self.run_dir, "sim.log"), errors="replace") as f:
                return "".join(f.readlines()[-lines:]).strip()
        except Exception:
            return ""

    def start(self, args):
        if self.proc is not None and self.proc.poll() is None:
            raise SimError("A simulator is already running (pid %d, card %s). Call `stop` first, or `restart` "
                           "to reboot the firmware on the same card." % (self.proc.pid, self.info.get("card")))
        if self.proc is not None:
            self.stop()

        data_dir = os.environ.get("DRUMBOY_SIM_DATA") or OWNER_DATA_DIR
        card = args.get("card") or os.environ.get("DRUMBOY_SIM_CARD") or os.path.join(data_dir, "drumboy.img")
        card = os.path.abspath(os.path.expanduser(card))
        keep = bool(args.get("keep_changes"))
        if keep and not args.get("confirm_owner_card"):
            real = os.path.realpath(card)
            for folder in {os.path.realpath(OWNER_DATA_DIR), os.path.realpath(data_dir)}:
                if real == folder or real.startswith(folder + os.sep):
                    raise SimError(
                        "Refused: `keep_changes` would let the firmware write to %s, one of the owner's own card "
                        "images in %s. Without `keep_changes` the simulator runs on a throwaway copy and the "
                        "image stays untouched. To really write to it, ask the owner, then pass "
                        "`confirm_owner_card: true` as well." % (card, folder))
        binary = os.path.expanduser(args.get("binary") or os.environ.get("DRUMBOY_SIM_BIN") or DEFAULT_BINARY)
        if not (os.path.isfile(binary) and os.access(binary, os.X_OK)):
            raise SimError("Simulator binary not found: %s. Build it (Simulator/README.md, \"Build\"), pass "
                           "`binary`, or set DRUMBOY_SIM_BIN." % binary)
        if not os.path.isfile(card):
            raise SimError("Card image not found: %s. Pass `card` with the path of a raw FAT32 card image "
                           "(Simulator/tools/make_card_image.sh makes one), or set DRUMBOY_SIM_CARD." % card)

        window = bool(args.get("window"))
        delay_scale = args.get("delay_scale", 0.2)
        boot_timeout_ms = args.get("boot_timeout_ms", 90000)

        run_dir = tempfile.mkdtemp(prefix="dbsim-")
        if len(os.path.join(run_dir, "s.sock")) > 96 or re.search(r"\s", run_dir):
            shutil.rmtree(run_dir, ignore_errors=True)      # Socket paths are limited to 103 characters
            run_dir = tempfile.mkdtemp(prefix="dbsim-", dir="/tmp")
        sock = os.path.join(run_dir, "s.sock")

        command = [binary, "--card", card, "--control", sock, "--out", run_dir, "--delay-scale", str(delay_scale)]
        if not keep:
            command.append("--card-copy")
        if not window:
            command.append("--headless")
        env = dict(os.environ)
        env["TMPDIR"] = run_dir + os.sep                     # The card copy lands here, so it goes with the folder
        env.pop("DRUMBOY_SIM_CARD_CLONE", None)

        log("starting: %s" % " ".join(command))
        with open(os.path.join(run_dir, "sim.log"), "wb") as out:
            try:
                proc = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                        cwd=run_dir, env=env, start_new_session=True)
            except OSError as e:
                shutil.rmtree(run_dir, ignore_errors=True)
                raise SimError("Could not start %s: %s" % (binary, e))
        self.proc, self.run_dir, self.sock = proc, run_dir, sock
        try:
            self.reaper = subprocess.Popen(
                [sys.executable, "-c", REAPER, str(proc.pid), process_start(proc.pid), run_dir, sock],
                stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        except OSError as e:
            log("no watchdog process: %s" % e)
            self.reaper = None
        self.info = {"pid": proc.pid, "card": card, "keep_changes": keep, "window": window, "binary": binary,
                     "socket": sock, "run_dir": run_dir, "delay_scale": delay_scale, "started": time.time()}

        began = time.time()
        state = self.wait_boot(boot_timeout_ms)
        self.info["boot_ms"] = int((time.time() - began) * 1000)
        self.slot_cursor = 1
        return state

    def wait_boot(self, timeout_ms):
        """Waits until the firmware leaves INIT; says in plain words why when it does not."""
        deadline = time.time() + timeout_ms / 1000.0
        last_sum, last_change = None, time.time()
        while True:
            if self.proc.poll() is not None:
                code, tail = self.proc.returncode, self.log_tail()
                self.stop()
                raise SimError("The simulator exited while starting (exit code %s).%s"
                               % (code, "\nIts output:\n" + tail if tail else ""))
            now, state = time.time(), None
            try:
                with Conn(self.sock, connect_timeout=0.3) as conn:
                    state = json.loads(self.ok(conn.send("state", 5.0), "state"))
            except (SimError, ValueError):
                state = None
            if state is not None:
                if state.get("menu") != "INIT":
                    break
                if state.get("lcd.checksum") != last_sum:
                    last_sum, last_change = state.get("lcd.checksum"), now
                elif now - last_change >= BOOT_STALL_S:
                    self.boot_failed(
                        "The firmware did not finish booting: its screen has shown the same picture for %d s "
                        "while still in the INIT menu (the picture is attached). On firmware 1.11 this is what a "
                        "card without the files in System/Image/*.bmp does, for example a card made for firmware "
                        "1.01: the screen then says SYSTEM FILE ERROR. Start again with a card image made for "
                        "this firmware." % int(BOOT_STALL_S))
            if now >= deadline:
                self.boot_failed("The firmware did not reach its main loop within %d s (its screen at that "
                                 "moment is attached, if it could be read)." % (timeout_ms // 1000))
            time.sleep(0.4)
        with Conn(self.sock) as conn:
            self.ask(conn, "wait-stable 300 5000", soft=True)
            return self.state(conn)

    def boot_failed(self, message):
        image = None
        try:
            image = self.screenshot()
        except Exception:
            pass
        tail = self.log_tail()
        self.stop()
        raise SimError(message + " The simulator was stopped." + ("\nIts output:\n" + tail if tail else ""), image)

    def restart(self, timeout_ms):
        self.require()
        began = time.time()
        with Conn(self.sock) as conn:
            before = self.state(conn).get("uptime_ms", 0)
            conn.send("restart", 5.0)                        # No reply: the process replaces itself
        for _ in range(50):                                  # Until the old instance is gone
            time.sleep(0.1)
            try:
                with Conn(self.sock, connect_timeout=0.1) as conn:
                    if self.state(conn).get("uptime_ms", 0) < before:
                        break
            except (SimError, ValueError):
                break
        state = self.wait_boot(timeout_ms)
        self.info["boot_ms"] = int((time.time() - began) * 1000)
        self.slot_cursor = 1
        return state

    def stop(self):
        """Stops the simulator this server started, and nothing else. Safe to call twice."""
        with self.stop_lock:
            proc, reaper, run_dir, sock = self.proc, self.reaper, self.run_dir, self.sock
            self.proc = self.reaper = self.run_dir = self.sock = None
            self.slot_cursor = None
            was_running = proc is not None and proc.poll() is None
            if was_running:
                try:
                    with Conn(sock, connect_timeout=1.0) as conn:
                        conn.send("quit", 2.0)               # Lets it remove its card copy itself
                except Exception:
                    pass
                for sig in (None, signal.SIGTERM, signal.SIGKILL):
                    if sig is not None and proc.poll() is None:
                        try:
                            proc.send_signal(sig)            # Our own child, not yet reaped: the pid is ours
                        except Exception:
                            pass
                    try:
                        proc.wait(timeout=3.0)
                        break
                    except subprocess.TimeoutExpired:
                        continue
                log("stopped simulator pid %d" % proc.pid)
            if reaper is not None:
                try:
                    reaper.stdin.close()
                    reaper.wait(timeout=10.0)
                except Exception:
                    pass
            if run_dir and os.path.basename(run_dir).startswith("dbsim-"):
                shutil.rmtree(run_dir, ignore_errors=True)
            return was_running

    # -- commands ------------------------------------------------------------------------------

    @staticmethod
    def ok(reply, line):
        """The text after `ok`; an `error ...` reply becomes a tool error with the simulator's words."""
        if reply is None:
            raise SimError("the simulator closed the connection instead of answering `%s`" % line)
        if reply == "ok" or reply == "":
            return ""
        if reply.startswith("ok "):
            return reply[3:].strip()
        if reply.startswith("error"):
            raise SimError("simulator: %s (command: %s)" % (reply[5:].strip() or "error", line))
        return reply

    def ask(self, conn, line, soft=False):
        try:
            return self.ok(conn.send(line, command_timeout(line)), line)
        except SimError:
            if soft:
                return None
            raise

    def state(self, conn):
        return json.loads(self.ask(conn, "state"))

    def brief(self, conn):
        state = self.state(conn)
        return {"menu": state.get("menu"), "play": state.get("play"), "record": state.get("record"),
                "alert": state.get("alert"), "tempo": state.get("tempo")}

    def screenshot(self, conn=None, panel=False):
        self.counter += 1
        path = os.path.join(self.run_dir, "shot-%d.png" % self.counter)
        line = ("window-screenshot " if panel else "screenshot ") + path
        if conn is None:
            with Conn(self.sock) as own:
                self.ask(own, line)
        else:
            self.ask(conn, line)
        try:
            with open(path, "rb") as f:
                data = f.read()
        finally:
            try:
                os.unlink(path)
            except OSError:
                pass
        if png_size(data) is None:
            raise SimError("the simulator wrote a screenshot that is not a PNG file")
        return data

    def level(self, conn, ms):
        words = self.ask(conn, "level %d" % ms).split()      # peak L R rms L R dBFS
        try:
            peak, rms = [float(words[1]), float(words[2])], [float(words[4]), float(words[5])]
        except (IndexError, ValueError):
            raise SimError("unexpected reply to `level`: %s" % " ".join(words))
        return {"peak_dbfs": peak, "rms_dbfs": rms, "silent": max(peak) <= SILENCE_DB, "listened_ms": ms}


# ----------------------------------------------------------------------------------------------
# Tools
# ----------------------------------------------------------------------------------------------

SIM = Simulator()


def text_block(value):
    return {"type": "text", "text": value if isinstance(value, str) else json.dumps(value, indent=2, sort_keys=True)}


def image_block(png):
    return {"type": "image", "data": base64.b64encode(png).decode("ascii"), "mimeType": "image/png"}


def save_copy(data_or_path, target, suffix):
    """Writes a file the caller asked for; never over an existing one."""
    target = os.path.abspath(os.path.expanduser(target))
    if not target.lower().endswith(suffix):
        raise SimError("`save_to` must end in %s: %s" % (suffix, target))
    if os.path.exists(target):
        raise SimError("`save_to` already exists, pick another name: %s" % target)
    if not os.path.isdir(os.path.dirname(target)):
        raise SimError("the folder of `save_to` does not exist: %s" % os.path.dirname(target))
    if isinstance(data_or_path, bytes):
        with open(target, "wb") as f:
            f.write(data_or_path)
    else:
        shutil.move(data_or_path, target)
    return target


def describe_run(state):
    info = SIM.info
    return {
        "running": True, "pid": info["pid"], "card": info["card"],
        "card_changes": "written to the card image itself" if info["keep_changes"]
                        else "thrown away on stop (the simulator runs on a copy)",
        "window": info["window"], "socket": info["socket"], "binary": info["binary"],
        "boot_ms": info.get("boot_ms"),
        "firmware_source_tree": source_version(),
        "firmware_note": "The control socket does not report a version. The running one is printed in the top "
                         "right corner of the screen; `firmware_source_tree` is read from the source files next "
                         "to this server and is only right if the binary was built from them.",
        "menu": state.get("menu"), "play": state.get("play"), "alert": state.get("alert"),
        "tempo": state.get("tempo"), "uptime_ms": state.get("uptime_ms"),
    }


def tool_start(args):
    state = SIM.start(args)
    return [text_block(describe_run(state)), image_block(SIM.screenshot())]


def tool_stop(args):
    was = SIM.stop()
    return [text_block("Simulator stopped." if was else "No simulator was running.")]


def tool_restart(args):
    state = SIM.restart(args.get("boot_timeout_ms", 90000))
    return [text_block(describe_run(state)), image_block(SIM.screenshot())]


def tool_status(args):
    if SIM.proc is None:
        return [text_block({"running": False, "hint": "Call `start` to launch the simulator."})]
    SIM.require()
    with Conn(SIM.sock) as conn:
        result = describe_run(SIM.state(conn))
    result["log_tail"] = SIM.log_tail(6)
    return [text_block(result)]


def tool_screen(args):
    SIM.require()
    with Conn(SIM.sock) as conn:
        if args.get("settle", True):
            SIM.ask(conn, "wait-stable 200 2000", soft=True)
        png = SIM.screenshot(conn, panel=bool(args.get("panel")))
        result = SIM.brief(conn)
    size = png_size(png)
    result["image"] = "%dx%d PNG, %s" % (size[0], size[1], "whole panel window" if args.get("panel") else "LCD")
    if args.get("save_to"):
        result["saved_to"] = save_copy(png, args["save_to"], ".png")
    return [text_block(result), image_block(png)]


def after_input(conn, args, extra=None):
    """What every input tool returns: the state after the input, and the screen when asked."""
    if args.get("settle", True):
        SIM.ask(conn, "wait-stable 200 2000", soft=True)
    result = SIM.brief(conn)
    if extra:
        result.update(extra)
    blocks = [text_block(result)]
    if args.get("screenshot"):
        blocks.append(image_block(SIM.screenshot(conn)))
    return blocks


def tool_press(args):
    SIM.require()
    keys = args["keys"].strip().upper()
    if not re.match(r"^[A-Z0-9_]+(\+[A-Z0-9_]+)*$", keys):
        raise SimError("`keys` is one key name or several joined with +, for example RHYTHM or MUTE+LAYER_3. "
                       "Key names: " + KEYS)
    line = "press " + keys + (" %d" % args["hold_ms"] if "hold_ms" in args else "")
    times = args.get("times", 1)
    SIM.slot_cursor = None                                   # May have moved the FILE cursor
    with Conn(SIM.sock) as conn:
        for _ in range(times):
            SIM.ask(conn, line)
        return after_input(conn, args, {"pressed": keys, "times": times})


def tool_turn(args):
    SIM.require()
    SIM.slot_cursor = None
    with Conn(SIM.sock) as conn:
        SIM.ask(conn, "turn %d %d" % (args["encoder"], args["detents"]))
        return after_input(conn, args, {"encoder": args["encoder"], "detents": args["detents"]})


def tool_sequence(args):
    SIM.require()
    commands = [c.strip() for c in args["commands"]]
    total = 0.0
    for line in commands:
        words = line.split()
        if not words or "\n" in line or "\r" in line:
            raise SimError("every command is one non-empty line")
        if words[0] in ("quit", "restart"):
            raise SimError("`%s` is not allowed in a sequence: use the `stop` or `restart` tool, which keep "
                           "track of the process." % words[0])
        if words[0] in ("screenshot", "window-screenshot", "record") and len(words) > 1:
            if os.path.isabs(words[1]) or ".." in words[1].split("/"):
                raise SimError("`%s` in a sequence takes a plain file name (it lands in the simulator's own "
                               "temporary folder, removed on stop). To keep a picture or a recording use the "
                               "`screen` or `record` tool with `save_to`." % words[0])
        total += command_timeout(line) - 10.0
    if total > 300:
        raise SimError("this sequence waits for more than 300 s in total; split it")
    SIM.slot_cursor = None
    stop_on_error = args.get("stop_on_error", True)
    replies, failed = [], False
    with Conn(SIM.sock) as conn:
        for line in commands:
            try:
                reply = conn.send(line, command_timeout(line))
            except SimError as e:
                reply = "error " + str(e)
            if reply is None:
                reply = "error the simulator closed the connection"
            replies.append({"command": line, "reply": reply if reply else "ok"})
            if reply.startswith("error"):
                failed = True
                if stop_on_error:
                    break
        blocks = [text_block({"replies": replies, "sent": len(replies), "of": len(commands), "failed": failed})]
        if args.get("screenshot"):
            try:
                blocks.append(image_block(SIM.screenshot(conn)))
            except SimError:
                pass
    if failed:
        bad = [r for r in replies if r["reply"].startswith("error")][0]
        raise ToolFailure([text_block("simulator: %s (command: %s)" % (bad["reply"][5:].strip(), bad["command"]))] + blocks)
    return blocks


class ToolFailure(Exception):
    """A tool error that carries its own content blocks."""

    def __init__(self, blocks):
        Exception.__init__(self, "tool failure")
        self.blocks = blocks


def tool_state(args):
    SIM.require()
    with Conn(SIM.sock) as conn:
        if args.get("field"):
            return [text_block({args["field"]: SIM.ask(conn, "get " + args["field"].strip())})]
        return [text_block(SIM.state(conn))]


def tool_warnings(args):
    SIM.require()
    with Conn(SIM.sock) as conn:
        parts = [p.strip() for p in SIM.ask(conn, "warnings").split("|")]
    try:
        count = int(parts[0])
    except ValueError:
        count = len(parts) - 1
    return [text_block({"count": count, "warnings": parts[1:]})]


def stop_playing(conn):
    """Presses PLAYSTOP if the sequencer runs and waits for it to stop (the bar plays out first)."""
    if SIM.ask(conn, "get play") != "1":
        return False
    SIM.ask(conn, "press PLAYSTOP")
    for _ in range(25):
        SIM.ask(conn, "wait 200")
        if SIM.ask(conn, "get play") == "0":
            return True
    raise SimError("pressed PLAYSTOP but the sequencer is still running after 5 s")


def start_playing(conn):
    if SIM.ask(conn, "get play") == "1":
        return False
    SIM.ask(conn, "press PLAYSTOP")
    for _ in range(15):
        SIM.ask(conn, "wait 200")
        if SIM.ask(conn, "get play") == "1":
            return True
    raise SimError("pressed PLAYSTOP but the sequencer did not start (look at the screen: a confirmation "
                   "box may be open)")


def tool_load_project(args):
    SIM.require()
    slot = args["slot"]
    notes = []
    with Conn(SIM.sock) as conn:
        if SIM.ask(conn, "get alert") != "0":
            raise SimError("A confirmation box is open on the device. Look at the screen and answer it first "
                           "(ADD, labelled SELECT on the panel, confirms).", SIM.screenshot(conn))
        if stop_playing(conn):
            notes.append("stopped the running sequencer first")
        if SIM.ask(conn, "get menu") != "RHYTHM":
            SIM.ask(conn, "press RHYTHM")
            SIM.ask(conn, "wait-menu RHYTHM 3000")
        SIM.ask(conn, "press FILE")
        SIM.ask(conn, "wait-menu FILE 3000")
        SIM.ask(conn, "press RIGHT")                         # FILE opens on NEW; one step right is LOAD
        SIM.ask(conn, "wait-stable 300 2000", soft=True)

        in_load, current = read_file_menu(SIM.screenshot(conn))
        from_screen = current is not None
        if from_screen and not in_load:
            raise SimError("The FILE menu cursor is not in the LOAD column, so nothing was loaded.", SIM.screenshot(conn))
        if not from_screen:
            current = SIM.slot_cursor
            if current is None:
                raise SimError("Could not read the slot number from this firmware's FILE screen, and keys were "
                               "pressed since the last boot, so the cursor position is unknown. Call `restart` "
                               "(the cursor is on slot 1 after a boot) and load again.", SIM.screenshot(conn))
            notes.append("slot number not readable on this screen layout: counted key presses instead")

        for attempt in range(2):
            up = (slot - current) % SLOT_COUNT
            key, count = ("UP", up) if up <= SLOT_COUNT // 2 else ("DOWN", SLOT_COUNT - up)
            for _ in range(count):
                SIM.ask(conn, "press " + key)
            SIM.ask(conn, "wait-stable 300 2000", soft=True)
            SIM.slot_cursor = slot
            if not from_screen:
                break
            in_load, current = read_file_menu(SIM.screenshot(conn))
            if current == slot and in_load:
                break
            if current is None or attempt == 1:
                raise SimError("Moved the FILE cursor but the screen does not show slot %d in the LOAD column, "
                               "so nothing was loaded." % slot, SIM.screenshot(conn))

        SIM.ask(conn, "press ADD")                           # ADD is the SELECT key
        SIM.ask(conn, "wait-stable 400 3000", soft=True)
        if SIM.ask(conn, "get alert") != "1":
            raise SimError("Slot %d is empty: the device did not ask LOAD FILE? (a slot that holds a project "
                           "shows a green mark next to LOAD)." % slot, SIM.screenshot(conn))
        SIM.ask(conn, "press ADD")                           # Confirm
        SIM.ask(conn, "wait 2500")
        SIM.ask(conn, "wait-stable 500 10000", soft=True)
        state = SIM.state(conn)
        result = {"loaded_slot": slot, "tempo": state.get("tempo"), "menu": state.get("menu"),
                  "notes_per_track": state.get("song.beats"), "notes": notes}
        if args.get("play"):
            start_playing(conn)
            SIM.ask(conn, "wait 1200")
            result["level"] = SIM.level(conn, 1000)
        result["play"] = SIM.state(conn).get("play")
        blocks = [text_block(result)]
        if args.get("screenshot", True):
            blocks.append(image_block(SIM.screenshot(conn)))
        return blocks


def tool_play(args):
    SIM.require()
    with Conn(SIM.sock) as conn:
        started = start_playing(conn)
        SIM.ask(conn, "wait 1200")
        result = SIM.brief(conn)
        result["was_already_playing"] = not started
        result["level"] = SIM.level(conn, args.get("listen_ms", 1000))
        blocks = [text_block(result)]
        if args.get("screenshot"):
            blocks.append(image_block(SIM.screenshot(conn)))
        return blocks


def tool_stop_playback(args):
    SIM.require()
    with Conn(SIM.sock) as conn:
        stopped = stop_playing(conn)
        result = SIM.brief(conn)
        result["was_playing"] = stopped
        return [text_block(result)]


def tool_record(args):
    SIM.require()
    ms = args["ms"]
    SIM.counter += 1
    scratch = os.path.join(SIM.run_dir, "rec-%d.wav" % SIM.counter)
    with Conn(SIM.sock) as conn:
        SIM.ask(conn, "record %s %d" % (scratch, ms))
        playing = SIM.ask(conn, "get play")
    if args.get("save_to"):
        target = save_copy(scratch, args["save_to"], ".wav")
    else:
        folder = os.environ.get("DRUMBOY_SIM_MCP_OUT") or os.path.join(tempfile.gettempdir(), "drumboy-sim-mcp")
        os.makedirs(folder, exist_ok=True)
        target = os.path.join(folder, "drumboy-%s-%d.wav" % (time.strftime("%Y%m%d-%H%M%S"), SIM.counter))
        shutil.move(scratch, target)
    result = {"wav": target, "requested_ms": ms, "play": playing}
    result.update(wav_levels(target))
    if result.get("silent") and playing != "1":
        result["hint"] = "Silence: the sequencer was not playing. Call `play` first, or press a pad while recording."
    return [text_block(result)]


def tool_gamepad(args):
    SIM.require()
    command = args["command"].strip()
    if not command or "\n" in command or "\r" in command:
        raise SimError("`command` is one line, for example `status` or `press south`")
    SIM.slot_cursor = None
    with Conn(SIM.sock) as conn:
        line = "gamepad " + command
        reply = SIM.ask(conn, line)
        return after_input(conn, args, {"command": line, "reply": reply or "ok"})


DEVICE = ("Drumboy Pro is a hardware drum machine: ten drum tracks, a step sequencer, a 960x540 screen, eight "
          "knobs and a panel of keys. The simulator runs its real firmware on this Mac, with a file standing in "
          "for the SD card. ")

BOOL = {"type": "boolean"}

TOOLS = [
    {
        "name": "start", "title": "Start the simulator", "handler": tool_start,
        "description": DEVICE +
            "This tool launches the simulator and waits until the firmware has booted (about 5 to 20 s), then "
            "returns its process id, the card in use, the menu it is on and a picture of the screen. Call it "
            "before any other tool. By default nothing shows on the Mac's display, no sound comes from the "
            "speakers (audio is still produced and can be measured or recorded), and the firmware works on a "
            "throwaway copy of the card image, so nothing it saves survives `stop`. Typical session: `start`, "
            "`load_project` with `play: true`, `screen`, `press` or `turn` to change things, `record`, `stop`. "
            "If the card does not suit the firmware (a card for firmware 1.01 on firmware 1.11 has no "
            "System/Image/*.bmp files) the boot stops on an error screen; this tool then says so and shows it. "
            "Only one simulator runs at a time, and the server stops it when the session ends.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
            "card": {"type": "string", "description": "Path of the SD card image (a raw FAT32 file). Default: "
                     "$DRUMBOY_SIM_CARD, else drumboy.img in ~/Library/Application Support/DrumboySim."},
            "window": dict(BOOL, description="true opens the panel window on the Mac's display and plays sound "
                           "through its speakers. Default false: hidden and silent."),
            "keep_changes": dict(BOOL, description="true lets the firmware write to the card image itself "
                                 "instead of a throwaway copy. Refused for images in ~/Library/Application "
                                 "Support/DrumboySim (the owner's own cards) unless confirm_owner_card is true."),
            "confirm_owner_card": dict(BOOL, description="Only with keep_changes, and only after the owner said "
                                       "yes: allows writing to one of the owner's own card images."),
            "binary": {"type": "string", "description": "Path of the DrumboySim program. Default: "
                       "$DRUMBOY_SIM_BIN, else the build folder next to this server."},
            "delay_scale": {"type": "number", "minimum": 0.01, "maximum": 1, "description": "Speed of the "
                            "firmware's own pauses: 0.2 (default) skips most of the boot animation, 1 is the "
                            "real device's timing."},
            "boot_timeout_ms": {"type": "integer", "minimum": 5000, "maximum": 300000,
                                "description": "How long to wait for the boot. Default 90000."},
        }},
    },
    {
        "name": "stop", "title": "Stop the simulator", "handler": tool_stop,
        "description": "Stops the simulator this server started and removes its temporary files, including the "
                       "throwaway card copy with anything the firmware saved to it. Recordings and pictures "
                       "saved with `save_to` stay. Does nothing if no simulator is running.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "restart", "title": "Reboot the firmware", "handler": tool_restart,
        "description": "Reboots the firmware like a power cycle, in the same process and on the same card "
                       "copy, then waits for the boot and returns the state and a picture of the screen. "
                       "Projects saved to the card before the restart are still there; the song in memory, "
                       "the open menu and all cursors are reset.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
            "boot_timeout_ms": {"type": "integer", "minimum": 5000, "maximum": 300000,
                                "description": "How long to wait for the boot. Default 90000."},
        }},
    },
    {
        "name": "status", "title": "Simulator status", "handler": tool_status, "read_only": True,
        "description": "Says whether the simulator is running and, if so, its process id, card image, control "
                       "socket, whether a window is open, the current menu and the last lines of its log.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "screen", "title": "Look at the screen", "handler": tool_screen, "read_only": True,
        "description": "Returns the device's 960x540 screen as a PNG image, with the name of the open menu and "
                       "the play, record, alert and tempo values. This is how to see what the firmware shows: "
                       "there is no text version of the screen. The firmware version is printed in the top "
                       "right corner. `alert` 1 means a confirmation box is open (ADD confirms it).",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
            "panel": dict(BOOL, description="true returns the whole panel window (keys, knobs and lights "
                          "around the screen) instead of the screen alone. Needs `start` with window: true."),
            "save_to": {"type": "string", "description": "Also write the PNG to this absolute path (must end "
                        "in .png and not exist yet)."},
            "settle": dict(BOOL, description="Wait up to 2 s for the picture to stop changing first. Default true."),
        }},
    },
    {
        "name": "press", "title": "Press keys", "handler": tool_press,
        "description": "Presses and releases one key of the panel, or several at once joined with +, and "
                       "returns the menu, play, record, alert and tempo values afterwards. Key names: " + KEYS +
                       ". PLAYSTOP (also PLAY) starts and stops the sequencer; REC arms recording. ADD is the "
                       "key labelled SELECT on the panel: it selects and confirms. CENTER is labelled GLOBAL "
                       "and opens the global page. UP, DOWN, LEFT and RIGHT move the cursor. FILE, DRUMKIT, "
                       "MIXER, RHYTHM, METRONOME, IO, FILTER_0, FILTER_1, EQ, EFFECT_0, EFFECT_1, REVERB, LFO, "
                       "LAYER_INST and LAYER_SONG each open their menu page. LAYER_0 to LAYER_9 are the ten "
                       "pads, one per drum track. The other keys (MUTE, FILL, STYLE, SONG, COPY, PASTE, CLEAR, "
                       "KNOB, RESET) act on the current page: look at the screen after pressing. Menu names "
                       "reported back: " + MENUS + ".",
        "inputSchema": {"type": "object", "additionalProperties": False, "required": ["keys"], "properties": {
            "keys": {"type": "string", "description": "A key name, or a chord such as MUTE+LAYER_3."},
            "hold_ms": {"type": "integer", "minimum": 1, "maximum": 10000,
                        "description": "Hold the key this long before releasing it (for long presses)."},
            "times": {"type": "integer", "minimum": 1, "maximum": 100, "description": "Repeat the press. Default 1."},
            "screenshot": dict(BOOL, description="Also return a picture of the screen afterwards."),
            "settle": dict(BOOL, description="Wait up to 2 s for the screen to stop changing. Default true."),
        }},
    },
    {
        "name": "turn", "title": "Turn a knob", "handler": tool_turn,
        "description": "Turns one of the eight knobs by a number of clicks and returns the state afterwards. "
                       "Knobs are numbered 0 to 7 here (knob 1 to 8 on the panel; 0 to 3 are the top row). "
                       "What a knob changes depends on the open menu: the screen shows the value next to it.",
        "inputSchema": {"type": "object", "additionalProperties": False, "required": ["encoder", "detents"],
                        "properties": {
            "encoder": {"type": "integer", "minimum": 0, "maximum": 7, "description": "Knob number, 0 to 7."},
            "detents": {"type": "integer", "minimum": -200, "maximum": 200,
                        "description": "Clicks: positive is clockwise, negative is counter-clockwise."},
            "screenshot": dict(BOOL, description="Also return a picture of the screen afterwards."),
            "settle": dict(BOOL, description="Wait up to 2 s for the screen to stop changing. Default true."),
        }},
    },
    {
        "name": "sequence", "title": "Run raw simulator commands", "handler": tool_sequence,
        "description": "Sends a list of raw control commands to the simulator, in order, and returns each "
                       "reply. Use it for several steps in one call or for commands that have no tool of their "
                       "own. Commands: press KEY[+KEY...] [hold_ms] | down KEY | up KEY | turn ENC(0-7) "
                       "DETENTS | button (the knob push button) | wait MS | wait-menu NAME [timeout_ms] | "
                       "wait-stable [quiet_ms] [timeout_ms] | level [ms] (audio peak and RMS in dBFS) | state | "
                       "get FIELD | expect FIELD OP VALUE (OP is == != < <= > >=) | dump-track N (1-10) | keys | "
                       "warnings | help | gamepad ... Example: [\"press RHYTHM\", \"wait-menu RHYTHM 2000\", "
                       "\"press PLAYSTOP\", \"wait 1500\", \"level 1000\"]. A reply that starts with `error` "
                       "makes the call fail with the simulator's own words.",
        "inputSchema": {"type": "object", "additionalProperties": False, "required": ["commands"], "properties": {
            "commands": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": MAX_SEQUENCE,
                         "description": "Commands, one per entry."},
            "stop_on_error": dict(BOOL, description="Stop at the first `error` reply. Default true."),
            "screenshot": dict(BOOL, description="Also return a picture of the screen at the end."),
        }},
    },
    {
        "name": "state", "title": "Read the firmware state", "handler": tool_state, "read_only": True,
        "description": "Returns the firmware's state as JSON: menu, play, record, alert, tempo, layer, bank, "
                       "lights (leds, led.*), keys held, notes per track (song.beats), mutes and fills, plugins, "
                       "screen checksum, audio level and uptime. With `field` it returns that one value.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
            "field": {"type": "string", "description": "One field name from the state, for example tempo or song.beats."},
        }},
    },
    {
        "name": "warnings", "title": "Firmware warnings", "handler": tool_warnings, "read_only": True,
        "description": "Returns the warnings the simulator has collected since boot (for example writes outside "
                       "the screen or a failed card access). An empty list means none.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "load_project", "title": "Load a project from the card", "handler": tool_load_project,
        "description": "Loads the project saved in a FILE slot of the card, the way a player does it: stops the "
                       "sequencer, opens RHYTHM then FILE, moves to the LOAD column, steps to the slot, presses "
                       "SELECT and confirms LOAD FILE?. It checks the slot number on the screen before loading "
                       "and fails without loading if the slot is empty. Returns the tempo, the number of notes "
                       "per track and a picture of the screen. The song in memory is replaced.",
        "inputSchema": {"type": "object", "additionalProperties": False, "required": ["slot"], "properties": {
            "slot": {"type": "integer", "minimum": 1, "maximum": SLOT_COUNT,
                     "description": "Slot number, 1 to 100 (FILE_001 to FILE_100 on the screen)."},
            "play": dict(BOOL, description="Start the sequencer after loading and report the audio level."),
            "screenshot": dict(BOOL, description="Return a picture of the screen at the end. Default true."),
        }},
    },
    {
        "name": "play", "title": "Start the sequencer", "handler": tool_play,
        "description": "Starts the sequencer if it is not running (the PLAYSTOP key), listens for a moment and "
                       "returns the state and the audio level in dBFS. `silent` true means nothing sounds: the "
                       "song may be empty, so load a project first.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {
            "listen_ms": {"type": "integer", "minimum": 100, "maximum": 10000,
                          "description": "How long to measure the level. Default 1000."},
            "screenshot": dict(BOOL, description="Also return a picture of the screen."),
        }},
    },
    {
        "name": "stop_playback", "title": "Stop the sequencer", "handler": tool_stop_playback,
        "description": "Stops the sequencer if it is running and waits until it has stopped (it plays the "
                       "current bar out first, up to a few seconds). The simulator itself keeps running.",
        "inputSchema": {"type": "object", "additionalProperties": False, "properties": {}},
    },
    {
        "name": "record", "title": "Record the audio output", "handler": tool_record,
        "description": "Records the device's audio output for a number of milliseconds into a WAV file "
                       "(stereo, 44.1 kHz) and returns its path with the peak and RMS level per channel in "
                       "dBFS. Works without a window. Start playback first, otherwise the recording is silent.",
        "inputSchema": {"type": "object", "additionalProperties": False, "required": ["ms"], "properties": {
            "ms": {"type": "integer", "minimum": 100, "maximum": MAX_RECORD_MS, "description": "Length in milliseconds."},
            "save_to": {"type": "string", "description": "Absolute path for the WAV file (must end in .wav and "
                        "not exist yet). Default: a new file in the system's temporary folder."},
        }},
    },
    {
        "name": "gamepad", "title": "Game controller input", "handler": tool_gamepad,
        "description": "Passes one command to the simulator's game controller support, which plays the device "
                       "from a gamepad (this part of the simulator is new and may change; `help` in `sequence` "
                       "lists what the running version accepts). Commands: status | buttons (names it knows) | "
                       "map (the active mapping) | plug | unplug | press BUTTON[+BUTTON...] [hold_ms] | down "
                       "BUTTON | up BUTTON | axis lx|ly|rx|ry|lt|rt VALUE | bind LINE | load FILE | reset. "
                       "Example: `plug`, then `press start` (PLAYSTOP in the built-in mapping).",
        "inputSchema": {"type": "object", "additionalProperties": False, "required": ["command"], "properties": {
            "command": {"type": "string", "description": "The command after the word gamepad, for example `press south`."},
            "screenshot": dict(BOOL, description="Also return a picture of the screen afterwards."),
            "settle": dict(BOOL, description="Wait up to 2 s for the screen to stop changing. Default true."),
        }},
    },
]
TOOL_BY_NAME = dict((t["name"], t) for t in TOOLS)

INSTRUCTIONS = (DEVICE + "Call `start` first, then `screen` to see the display, `press` and `turn` to play it, "
                "`load_project` and `play` to hear a saved project, `record` for a WAV file, and `stop` when done. "
                "The simulator is hidden and silent unless `start` is given `window: true`.")


def check_arguments(schema, args):
    """A small subset of JSON Schema, enough to tell the caller what is wrong with its arguments."""
    if not isinstance(args, dict):
        return "arguments must be an object"
    props = schema.get("properties", {})
    for name in schema.get("required", []):
        if name not in args:
            return "missing argument `%s`" % name
    for name, value in args.items():
        if name not in props:
            return "unknown argument `%s` (this tool takes: %s)" % (name, ", ".join(sorted(props)) or "nothing")
        kind = props[name].get("type")
        if kind == "boolean" and not isinstance(value, bool):
            return "`%s` must be true or false" % name
        if kind == "string" and not isinstance(value, str):
            return "`%s` must be a string" % name
        if kind in ("integer", "number"):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                return "`%s` must be a number" % name
            if kind == "integer" and int(value) != value:
                return "`%s` must be a whole number" % name
            if "minimum" in props[name] and value < props[name]["minimum"]:
                return "`%s` must be at least %s" % (name, props[name]["minimum"])
            if "maximum" in props[name] and value > props[name]["maximum"]:
                return "`%s` must be at most %s" % (name, props[name]["maximum"])
            if kind == "integer":
                args[name] = int(value)
        if kind == "array":
            if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
                return "`%s` must be a list of strings" % name
            if len(value) < props[name].get("minItems", 0):
                return "`%s` must not be empty" % name
            if len(value) > props[name].get("maxItems", 10 ** 9):
                return "`%s` takes at most %d entries" % (name, props[name]["maxItems"])
    return None


def call_tool(name, args):
    """Runs one tool and returns the `tools/call` result."""
    tool = TOOL_BY_NAME[name]
    problem = check_arguments(tool["inputSchema"], args)
    if problem:
        return {"content": [text_block("%s: %s" % (name, problem))], "isError": True}
    try:
        return {"content": tool["handler"](args), "isError": False}
    except ToolFailure as e:
        return {"content": e.blocks, "isError": True}
    except SimError as e:
        blocks = [text_block(str(e))]
        if e.image:
            blocks.append(image_block(e.image))
        return {"content": blocks, "isError": True}
    except Exception as e:                                   # A bug here must not take the server down
        log("internal error in %s:\n%s" % (name, traceback.format_exc()))
        return {"content": [text_block("internal error in the %s tool: %s: %s" % (name, type(e).__name__, e))],
                "isError": True}


# ----------------------------------------------------------------------------------------------
# Protocol
# ----------------------------------------------------------------------------------------------

WRITE_LOCK = threading.Lock()
CALLS = queue.Queue()
MAIN_DONE = threading.Event()


def send(message):
    data = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n"
    with WRITE_LOCK:                                         # Raw descriptor: no buffer lock held at exit
        view = memoryview(data)
        while len(view):
            view = view[os.write(1, view):]


def reply(request_id, result):
    send({"jsonrpc": "2.0", "id": request_id, "result": result})


def fail(request_id, code, message):
    send({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def tool_list():
    out = []
    for tool in TOOLS:
        entry = {"name": tool["name"], "title": tool["title"], "description": tool["description"],
                 "inputSchema": tool["inputSchema"],
                 "annotations": {"title": tool["title"], "readOnlyHint": bool(tool.get("read_only")),
                                 "openWorldHint": False}}
        out.append(entry)
    return out


def handle(message):
    """Answers one message. Tool calls are queued for the main thread; the rest is answered here."""
    if not isinstance(message, dict):
        fail(None, -32600, "Invalid request: expected one JSON object per line (batches are not supported)")
        return
    method, request_id = message.get("method"), message.get("id")
    if method is None:
        return                                               # A response to something: we never ask
    if "id" not in message:
        return                                               # A notification: nothing to answer
    params = message.get("params") or {}
    if method == "initialize":
        wanted = params.get("protocolVersion") if isinstance(params, dict) else None
        reply(request_id, {
            "protocolVersion": wanted if wanted in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0],
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": SERVER_NAME, "title": SERVER_TITLE, "version": SERVER_VERSION},
            "instructions": INSTRUCTIONS,
        })
    elif method == "ping":
        reply(request_id, {})
    elif method == "tools/list":
        reply(request_id, {"tools": tool_list()})
    elif method == "tools/call":
        name = params.get("name") if isinstance(params, dict) else None
        if name not in TOOL_BY_NAME:
            fail(request_id, -32602, "Unknown tool: %s" % name)
            return
        CALLS.put((request_id, name, params.get("arguments") or {}))
    else:
        fail(request_id, -32601, "Method not found: %s" % method)


def read_stdin():
    """Reader thread: keeps answering pings while a tool call runs, and notices stdin closing."""
    pending, open_ = b"", True
    try:
        while open_:
            chunk = os.read(0, 65536)
            if not chunk:
                break
            pending += chunk
            while open_ and b"\n" in pending:
                raw, _, pending = pending.partition(b"\n")
                line = raw.strip()
                if not line:
                    continue
                try:
                    try:
                        message = json.loads(line.decode("utf-8"))
                    except (ValueError, UnicodeDecodeError):
                        fail(None, -32700, "Parse error: not a JSON message")
                        continue
                    handle(message)
                except OSError:                              # stdout is gone: so is the client
                    open_ = False
                except Exception:
                    log("error handling a message:\n" + traceback.format_exc())
    except Exception as e:
        log("stdin: %s" % e)
    CALLS.put(None)                                          # stdin closed: the client is gone
    if not MAIN_DONE.wait(EOF_GRACE_S):
        log("stdin closed while a tool call was still running: stopping the simulator now")
        SIM.stop()
        os._exit(0)


def on_signal(signum, frame):
    raise SystemExit(0)


def main():
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        signal.signal(sig, on_signal)
    threading.Thread(target=read_stdin, name="stdin", daemon=True).start()
    log("ready (python %s, pid %d)" % (sys.version.split()[0], os.getpid()))
    try:
        while True:
            item = CALLS.get()
            if item is None:
                break
            request_id, name, args = item
            result = call_tool(name, args)
            try:
                reply(request_id, result)
            except OSError:
                break
    finally:
        try:
            SIM.stop()
        finally:
            MAIN_DONE.set()
            log("exit")


if __name__ == "__main__":
    main()
