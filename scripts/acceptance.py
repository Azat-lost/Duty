"""Duty device acceptance. Use only a disposable, unlocked, dedicated test target.
No installation, permission grants, network changes, data clearing or model download.
Requires an already installed test APK, staged model, adb, and Python 3.10+.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
import xml.etree.ElementTree as ET

PKG = "dev.duty.local"
COMPONENT = PKG + "/.MainActivity"
ACTIVITY = re.compile(r"\bdev\.duty\.local/(?:dev\.duty\.local)?\.MainActivity\b")
PNG = b"\x89PNG\r\n\x1a\n"


class Failure(Exception):
    pass


def require(condition, message):
    if not condition:
        raise Failure(message)


def inspect_package(dump):
    require("Package [" + PKG + "]" in dump and "codePath=" in dump,
            "Cannot verify installed package via dumpsys package.")
    require(not re.search(r"\bandroid\.permission\.INTERNET\b", dump),
            "Installed package reports INTERNET. Stop and inspect the merged manifest.")


def inspect_airplane(air, connectivity):
    require(air.strip() == "1", "Airplane mode must already be on for this test.")
    default = re.findall(r"(?im)^\s*Active default network:\s*([^\r\n]+)", connectivity)
    require(default and all(v.strip().lower() in ("none", "null") for v in default),
            "No proof of disconnected default network. Check Ethernet/Wi-Fi or dumpsys format. "
            "--app-offline-only is a weaker, separately labelled test.")


def center(node):
    match = re.fullmatch(r"\[(\d+),(\d+)\]\[(\d+),(\d+)\]", node.get("bounds", ""))
    require(match, "View has no usable screen coordinates.")
    x, y, r, b = map(int, match.groups())
    require(r > x and b > y, "View not visible.")
    return ((x + r) // 2, (y + b) // 2)


def select(xml):
    result = {}
    for v in ET.fromstring(xml).iter("node"):
        name = v.get("content-desc", "")
        if v.get("package") == PKG and name.startswith("duty_"):
            result[name[5:]] = dict(v.attrib)
    return result


def check_answer(views, prompt, codes):
    require("assistant" in views and "user" in views, "Missing chat bubbles.")
    user, bot = views["user"], views["assistant"]
    require(user.get("text") == prompt, "Last user message does not match the typed prompt.")
    require(center(bot)[1] > center(user)[1], "Assistant bubble is not after the user bubble.")
    text = bot.get("text", "").strip()
    require(re.search("[А-Яа-яЁё]{3,}", text), "Reply lacks a Cyrillic word.")
    for code in codes:
        require(re.search(r"(?<!\d)" + re.escape(code) + r"(?!\d)", text),
                "Reply lacks an expected random marker. Inspect model output.")
    return text


class Test:
    def __init__(self, args):
        self.a = args
        self.start = time.monotonic()
        self.result = {
            "status": "RUNNING", "package": PKG,
            "scope": "APP_NO_INTERNET_ONLY" if args.app_offline_only else "AIRPLANE_AT_CHECKPOINTS",
            "events": [],
        }
        self.dump_path = "/data/local/tmp/duty_" + secrets.token_hex(10) + ".xml"

    def log(self, label, **data):
        event = dict(seconds=round(time.monotonic() - self.start, 2), event=label, **data)
        print(json.dumps(event, ensure_ascii=True), flush=True)
        self.result["events"].append(event)
        (self.a.out / "result.json").write_text(
            json.dumps(self.result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def adb(self, *args, allow_error=False, timeout=35):
        cmd = [self.a.adb, "-s", self.a.serial, *args]
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, check=False)
        if not allow_error:
            require(p.returncode == 0, f"adb {args[0]} failed (exit {p.returncode})")
        return p.stdout

    def shell(self, *args, **kw):
        return self.adb("shell", *args, **kw).decode("utf-8", errors="replace").strip()

    def network(self, phase):
        inspect_package(self.shell("dumpsys", "package", PKG))
        if not self.a.app_offline_only:
            inspect_airplane(self.shell("settings", "get", "global", "airplane_mode_on"),
                             self.shell("dumpsys", "connectivity"))
        self.log("network_checked", phase=phase, scope=self.result["scope"])

    def focused(self):
        win = self.shell("dumpsys", "window", "windows")
        if "mCurrentFocus=" not in win:
            win = self.shell("dumpsys", "window")
        require(any(ACTIVITY.search(s) for s in win.splitlines() if "mCurrentFocus=" in s),
                "Duty is not the focused activity. Unlock the dedicated target and close overlays.")

    def screen(self):
        try:
            result = self.shell("uiautomator", "dump", self.dump_path, allow_error=True)
            if "ERROR:" in result:
                return {}
            xml = self.adb("exec-out", "cat", self.dump_path, allow_error=True)
            return select(xml)
        except ET.ParseError:
            return {}
        finally:
            self.shell("rm", "-f", self.dump_path, allow_error=True)

    def tap(self, views, name):
        target = views.get(name)
        require(target and target.get("enabled") == "true", f"Missing or disabled duty_{name}.")
        x, y = center(target)
        self.focused()
        self.shell("input", "tap", str(x), str(y))

    def wait(self, predicate, phase, load=False):
        end = time.monotonic() + self.a.timeout
        while time.monotonic() < end:
            views = self.screen()
            if "error" in views or "missing" in views:
                raise Failure("Duty reports an error or missing model during " + phase)
            if load and "load" in views and "ready" not in views and "busy" not in views:
                if views["load"].get("enabled") == "true":
                    self.tap(views, "load")
                    load = False
            elif predicate(views):
                return views
            time.sleep(1)
        raise Failure("Timed out during " + phase + ". Check model, target and UI descriptions.")

    def launch(self):
        status = self.shell("am", "start", "-W", "-n", COMPONENT, timeout=90)
        require("Error" not in status, "Activity launch failed.")
        return self.wait(lambda v: "ready" in v and "prompt" in v, "model loading", load=True)

    def send(self, views, prompt):
        require(re.fullmatch("[a-zA-Z0-9 ]+", prompt), "Only internal ASCII test prompts allowed.")
        self.tap(views, "prompt")
        time.sleep(.45)
        self.focused()
        self.shell("input", "text", prompt.replace(" ", "%s"))
        ready = self.wait(lambda v: v.get("prompt", {}).get("text") == prompt
                          and v.get("send", {}).get("enabled") == "true", "prompt entry")
        self.tap(ready, "send")
        return self.wait(lambda v: "ready" in v and "busy" not in v
                         and v.get("user", {}).get("text") == prompt
                         and "assistant" in v and center(v["assistant"])[1] > center(v["user"])[1],
                         "generating a reply")

    def evidence(self, views, label):
        # Store only Duty's relevant nodes. Never retain dumpsys output or the raw UI hierarchy.
        self.network(label)
        self.focused()
        xml = ET.Element("duty", package=PKG, phase=label)
        for role in ("ready", "user", "assistant"):
            ET.SubElement(xml, "node", views[role])
        ET.ElementTree(xml).write(self.a.out / (label + ".xml"), encoding="utf-8", xml_declaration=True)
        png = self.adb("exec-out", "screencap", "-p")
        require(png.startswith(PNG) and b"IEND" in png[-16:], "Missing or invalid PNG.")
        self.focused()
        (self.a.out / (label + ".png")).write_bytes(png)
        self.log("captured", phase=label, png_sha256=hashlib.sha256(png).hexdigest())

    def run(self):
        require(self.adb("get-state").strip() == b"device", "Target unavailable.")
        if not self.a.test_device:
            require(re.fullmatch("emulator-[0-9]+", self.a.serial) and
                    any(self.shell("getprop", key) == "1" for key in ("ro.kernel.qemu", "ro.boot.qemu")),
                    "Expected explicit emulator-N and QEMU. Other dedicated devices require --test-device.")
        self.network("before")
        views = self.launch()
        if "user" in views or "assistant" in views:
            self.tap(views, "new")
            views = self.wait(lambda v: "ready" in v and "prompt" in v and "user" not in v
                              and "assistant" not in v, "opening a fresh chat")
        self.log("empty_chat_ready")
        first = str(10000 + secrets.randbelow(40000))
        second = str(50000 + secrets.randbelow(50000))
        one = "In Russian using Cyrillic write one short greeting with code " + first
        two = ("In Russian using Cyrillic write one short line with both the previous code "
               "and this new code " + second)
        views = self.send(views, one)
        self.evidence(views, "first")
        check_answer(views, one, [first])
        self.log("first_answer_checked", code=first)
        views = self.send(views, two)
        self.evidence(views, "second")
        answer = check_answer(views, two, [first, second])
        self.log("context_checked", second=second)
        self.shell("am", "force-stop", PKG)
        time.sleep(1)
        pid = self.shell("pidof", PKG, allow_error=True)
        require(not pid, "Duty process did not stop.")
        self.log("process_stopped")
        views = self.launch()
        self.evidence(views, "restart")
        require(check_answer(views, two, [first, second]) == answer, "Reply changed after restart.")
        self.log("saved_dialog_checked")


def self_test():
    """Parser tests with synthetic adb output only. No subprocess or device."""
    def refused(fn, *args):
        try:
            fn(*args)
        except Failure:
            return
        raise Failure("Negative fixture passed unexpectedly")

    dump = f"Package [{PKG}] (245)\n  codePath=/fixture"
    inspect_package(dump)
    refused(inspect_package, dump + "\nandroid.permission.INTERNET")
    refused(inspect_package, dump.replace(PKG, "another.package"))
    inspect_airplane("1", "Active default network: none")
    refused(inspect_airplane, "0", "Active default network: none")
    refused(inspect_airplane, "1", "Active default network: 101")
    refused(inspect_airplane, "1", "Unknown")
    xml = f"""<hierarchy>
        <node package="{PKG}" content-desc="duty_user" text="hello" bounds="[0,0][40,90]"/>
        <node package="{PKG}" content-desc="duty_assistant" text="Привет 12345 67890" bounds="[0,100][40,190]"/>
        <node package="other" content-desc="duty_assistant" text="wrong application"/>
        </hierarchy>"""
    rows = select(xml)
    require(check_answer(rows, "hello", ["12345", "67890"]) == "Привет 12345 67890", "Wrong text")
    refused(check_answer, rows, "hello", ["1234"])
    refused(check_answer, rows, "hello", ["12345", "00000"])
    refused(check_answer, rows, "another prompt", ["12345"])
    rows["assistant"]["text"] = "Hi 12345"
    refused(check_answer, rows, "hello", ["12345"])
    print("PASS synthetic policy, network, XML filtering, Cyrillic and marker checks. No device tested.")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--self-test", action="store_true", help="Run synthetic parser tests only.")
    p.add_argument("--serial")
    p.add_argument("--synthetic-only", action="store_true",
                   help="Confirm the target has only synthetic data. Full-screen screenshots are saved.")
    p.add_argument("--test-device", action="store_true", help="Allow a dedicated, authorized physical test device.")
    p.add_argument("--app-offline-only", action="store_true",
                   help="Check package permission only. This is NOT a full airplane-mode run.")
    p.add_argument("--adb", default="adb")
    p.add_argument("--timeout", type=int, default=600, help="Seconds per model/UI wait.")
    p.add_argument("--out", type=Path, help="New evidence directory.")
    a = p.parse_args()
    if a.self_test:
        if len(sys.argv) != 2:
            p.error("Run --self-test alone. It does not test a device.")
        self_test()
        return 0
    if a.timeout <= 0 or not a.serial or not a.serial.strip() or not a.synthetic_only or a.out is None:
        p.error("Supply --serial and --synthetic-only and --out. Timeout must be positive.")
    a.out.mkdir(parents=True, exist_ok=False)
    run = Test(a)
    try:
        run.run()
    except (Failure, OSError, subprocess.TimeoutExpired) as e:
        run.result["status"] = "FAIL"
        run.log("failure", reason=str(e))
        return 1
    run.result["status"] = "PASS_APP_ONLY" if a.app_offline_only else "PASS_AIRPLANE_CHECKPOINTS"
    run.log("complete", status=run.result["status"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
