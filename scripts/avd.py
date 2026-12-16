"""Private, fresh x86_64 emulator for the Duty debug APK. Python 3.10+.

No install of the APK, no model transfer, no edits to existing AVDs. A successful
static check does not guarantee CPU features, dlopen() or inference will work.
--install-in-private-sdk is only for DUTY_TOOL_ROOT/sdk, defaulting to
LOCALAPPDATA/DutyBuild/sdk. License prompts remain interactive.
"""
import argparse
import ctypes
import io
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess as sp
import sys
import tempfile
import time
import uuid
import zipfile

GIB = 1024**3
JNI = "liblitertlm_jni.so"
# Android NDK public system libraries for the API 35/36 test images.
SYSTEM = {"lib" + x + ".so" for x in (
    "android c m dl log z EGL GLESv1_CM GLESv2 GLESv3 vulkan OpenSLES OpenMAXAL "
    "aaudio camera2ndk jnigraphics mediandk nativewindow binder_ndk sync "
    "neuralnetworks amidi"
).split()}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def needed(data):
    """Read ELF64 SHT_DYNAMIC and the referenced dynstr. Never load native code."""
    require(data[:7] == b"\x7fELF\x02\x01\x01" and
            struct.unpack_from("<HH", data, 16) == (3, 62), "Expected ELF64 x86_64 shared object")
    base = struct.unpack_from("<Q", data, 40)[0]
    stride, count = struct.unpack_from("<HH", data, 58)
    require(stride == 64 and 0 < count <= 8192 and base + count*64 <= len(data), "Bad ELF sections")
    sections = [struct.unpack_from("<IIQQQQIIQQ", data, base+i*stride) for i in range(count)]
    dyn = [s for s in sections if s[1] == 6]
    require(len(dyn) == 1, "Cannot verify ELF dependencies (missing or ambiguous SHT_DYNAMIC)")
    _, _, _, _, offset, size, link, _, _, width = dyn[0]
    require(width == 16 and 0 < size <= 1024*1024 and size % 16 == 0 and
            offset+size <= len(data) and link < count, "Bad ELF dynamic section")
    st = sections[link]
    require(st[1] == 3 and st[4]+st[5] <= len(data), "Bad ELF string table")
    names = set()
    for pos in range(offset, offset+size, 16):
        tag, n = struct.unpack_from("<QQ", data, pos)
        if tag == 0:
            return names
        if tag == 1:
            begin = st[4]+n
            end = data.find(b"\0", begin, min(st[4]+st[5], begin+257))
            require(end > begin, "Invalid DT_NEEDED")
            names.add(data[begin:end].decode("ascii"))
    raise ValueError("Unterminated SHT_DYNAMIC")


def inspect(apk):
    prefix = "lib/x86_64/"
    with zipfile.ZipFile(apk) as z:
        names = z.namelist()
        require("AndroidManifest.xml" in names and "classes.dex" in names,
                "Expected a standalone debug APK")
        require(len(names) == len(set(names)), "APK has duplicate entries")
        seen, todo, total = set(), {JNI}, 0
        while todo:
            name = todo.pop()
            if name in seen or name in SYSTEM:
                continue
            require(re.fullmatch(r"lib[a-zA-Z0-9_+.-]+\.so", name) and prefix+name in names,
                    f"No verified {prefix}{name}. Do not use this AVD. Check ABI / test ARM64.")
            entry = z.getinfo(prefix+name)
            total += entry.file_size
            require(entry.file_size <= 512*1024**2 and total <= GIB, "Library size limit exceeded")
            seen.add(name)
            todo.update(needed(z.read(entry)))
        return sorted(seen)


def self_test():
    # Only synthetic buffers. No Android binaries, emulator processes or commands.
    def elf(dep):
        data = bytearray(384)
        data[:7] = b"\x7fELF\x02\x01\x01"
        struct.pack_into("<HH", data, 16, 3, 62)
        struct.pack_into("<Q", data, 40, 64)
        struct.pack_into("<HH", data, 58, 64, 3)
        struct.pack_into("<IIQQQQIIQQ", data, 128, 0, 6, 0, 0, 256, 32, 2, 0, 8, 16)
        struct.pack_into("<IIQQQQIIQQ", data, 192, 0, 3, 0, 0, 288, 96, 0, 0, 1, 0)
        struct.pack_into("<QQ", data, 256, 1, 1)
        data[289:289+len(dep)] = dep
        return bytes(data)

    good = elf(b"libc.so")
    wrong = bytearray(good)
    wrong[18] = 183
    for libs, expected in [
        ({}, False), ({JNI: wrong}, False), ({JNI: elf(b"libmore.so")}, False),
        ({JNI: b"broken"}, False), ({JNI: good}, True),
        ({JNI: elf(b"libmore.so"), "libmore.so": good}, True),
    ]:
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            z.writestr("AndroidManifest.xml", b"test")
            z.writestr("classes.dex", b"test")
            for name, data in libs.items():
                z.writestr("lib/x86_64/"+name, data)
        try:
            passed = inspect(stream) == sorted(libs)
        except ValueError:
            passed = False
        require(passed == expected, "ABI test failed")
    print("PASS 6 synthetic APK/ELF checks. No emulator started.")


def check_ram():
    if os.name == "nt":
        class Status(ctypes.Structure):
            _fields_ = [("length", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [
                (name, ctypes.c_uint64) for name in ("ram", "avail", "page", "pageavail",
                                                     "vm", "vmavail", "extra")]
        st = Status()
        st.length = ctypes.sizeof(st)
        require(ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)), "RAM check failed")
        ram, available = st.ram, st.avail
    elif sys.platform.startswith("linux"):
        values = dict(re.findall(r"^(MemTotal|MemAvailable):\s*(\d+)", Path("/proc/meminfo").read_text(), re.M))
        ram, available = (int(values[k])*1024 for k in ("MemTotal", "MemAvailable"))
    elif sys.platform == "darwin":
        ram = int(sp.check_output(["/usr/sbin/sysctl", "-n", "hw.memsize"]))
        available = None
    else:
        raise ValueError("Unknown host. Verify RAM and acceleration manually.")
    print("Host RAM GiB", round(ram/GIB, 1), "available",
          round(available/GIB, 1) if available is not None else "unknown")
    require(ram >= 14*GIB and (available is None or available >= 8*GIB),
            "8 GiB guest needs a host with about 16 GiB and 8 GiB currently available")


def sdk_tool(sdk, name):
    suffix = ".bat" if os.name == "nt" else ""
    top = sdk / "cmdline-tools"
    choices = [top/"latest"] + sorted(
        [p for p in top.iterdir() if re.fullmatch(r"\d+(\.\d+)*", p.name)],
        key=lambda p: tuple(map(int,p.name.split("."))), reverse=True)
    for d in choices:
        tool = d / "bin" / (name+suffix)
        if tool.is_file():
            return tool
    raise ValueError(f"Install Android SDK command-line tools ({name}) first")


def guest_serial(adb, env, name, existing, timeout):
    def query(*args):
        try:
            result = sp.run([adb,*args], env=env, capture_output=True, text=True,
                            errors="replace", timeout=10)
            return result.stdout.strip() if result.returncode == 0 else ""
        except sp.TimeoutExpired:
            return ""
    deadline = time.monotonic()+timeout
    while time.monotonic() < deadline:
        ready = re.findall(r"^(emulator-\d+)\s+device\b", query("devices"), re.M)
        for serial in set(ready)-existing:
            if name not in query("-s",serial,"emu","avd","name").splitlines():
                continue
            if query("-s",serial,"shell","getprop","sys.boot_completed") != "1":
                continue
            require(query("-s",serial,"shell","getprop","ro.product.cpu.abi") == "x86_64",
                    "Unexpected guest ABI")
            free = query("-s",serial,"shell","df","-k","/data").splitlines()
            fields = free[-1].split() if free else []
            require(len(fields) >= 4 and fields[3].isdigit() and int(fields[3])*1024 >= 6*GIB,
                    "Guest needs 6 GiB available under /data. Inspect emulator console and df.")
            return serial
        time.sleep(3)
    raise ValueError("No confirmed, booted Duty AVD. Check launch log. Do not use another serial.")


def launch(args):
    sdk_raw = args.sdk or os.getenv("ANDROID_HOME") or os.getenv("ANDROID_SDK_ROOT")
    require(sdk_raw, "Set ANDROID_HOME or pass --sdk")
    sdk = Path(sdk_raw).resolve(strict=True)
    require(sdk.is_dir(), "Expected Android SDK directory")
    require(platform.machine().lower() in ("amd64", "x86_64"), "Requires x64 host")
    if os.name == "nt":
        require(not re.search(r'[&|<>^%!"]', str(sdk)), "Use a simple local SDK path")
    check_ram()
    suffix = ".exe" if os.name=="nt" else ""
    adb = sdk / "platform-tools" / ("adb"+suffix)
    emu = sdk / "emulator" / ("emulator"+suffix)
    avd = sdk_tool(sdk, "avdmanager")
    require(adb.is_file(), "Install SDK platform-tools first")
    default_root = Path(os.environ.get("LOCALAPPDATA",Path.home()))/"DutyBuild"
    tool_root = Path(os.getenv("DUTY_TOOL_ROOT") or default_root).resolve()
    base = tool_root/"avds"
    base.mkdir(parents=True,exist_ok=True)
    require(shutil.disk_usage(base).free >= 24*GIB, f"Need 24 GiB free near {base}")
    if os.name=="nt":
        require(not re.search(r'[&|<>^%!"]', str(base)), "Use a simple local AVD path")
    package = f"system-images;android-{args.api};google_apis;x86_64"
    system = sdk.joinpath(*package.split(";"))/"system.img"
    env = {**os.environ, "ANDROID_HOME":str(sdk), "ANDROID_SDK_ROOT":str(sdk)}
    missing = [k for k,path in (("emulator",emu),(package,system)) if not path.is_file()]
    if missing:
        require(args.install_in_private_sdk,
                "Packages absent: "+", ".join(missing)+". Use --install-in-private-sdk only for a dedicated SDK.")
        require(sdk == tool_root/"sdk", "Refusing to modify an SDK outside DUTY_TOOL_ROOT/sdk")
        require(shutil.disk_usage(sdk).free >= 10*GIB, "SDK disk space insufficient")
        print("Installing in",sdk,missing,". Read license terms manually if prompted.",flush=True)
        sp.run([sdk_tool(sdk,"sdkmanager"),"--sdk_root="+str(sdk),"--install",*missing],env=env,check=True)
        require(emu.is_file() and system.is_file(), "SDK packages not installed")
    sp.run([emu,"-accel-check"],env=env,check=True,timeout=60)
    existing = set(re.findall(r"^emulator-\d+",sp.check_output(
        [adb,"devices"],env=env,text=True,errors="replace",timeout=30), re.M))
    name = "Duty"+str(args.api)+"_"+uuid.uuid4().hex[:10]
    home = Path(tempfile.mkdtemp(prefix=name+"_",dir=base)).resolve()
    env["ANDROID_AVD_HOME"] = str(home)
    data = home/(name+".avd")
    print("ANDROID_AVD_HOME="+str(home), "AVD="+name, sep="\n", flush=True)
    # This 'no' is only for avdmanager's custom hardware profile question.
    # It is never sent to sdkmanager or any license prompt.
    sp.run([avd,"create","avd","-n",name,"-k",package,"-p",str(data),"-d","pixel_6"],
           env=env,input=b"no\n",check=True,timeout=180)
    cfg = data/"config.ini"
    require(cfg.is_file() and not cfg.is_symlink() and cfg.resolve().parent.parent==home,
            "Expected newly created private config.ini")
    settings = {"disk.dataPartition.size":"12G", "hw.ramSize":"8192", "hw.cpu.ncore":"4",
                "hw.keyboard":"yes", "hw.camera.front":"none", "hw.camera.back":"none"}
    keep = [line for line in cfg.read_text(encoding="utf8").splitlines()
            if line.split("=",1)[0].strip() not in settings]
    cfg.write_text("\n".join(keep+[k+"="+v for k,v in settings.items()])+"\n",encoding="utf8")
    command = [emu,"-avd",name,"-memory","8192","-no-snapshot","-no-audio","-no-boot-anim",
               "-accel","on","-gpu","auto"]
    if args.headless:
        command.append("-no-window")
    log = home/"launch.log"
    print("AVD_LOG="+str(log),flush=True)
    with log.open("xb") as f:
        process = sp.Popen(command, env=env, stdout=f, stderr=sp.STDOUT, stdin=sp.DEVNULL,
                           creationflags=sp.CREATE_NEW_PROCESS_GROUP if os.name=="nt" else 0,
                           start_new_session=os.name!="nt")
    print("AVD_PID="+str(process.pid),flush=True)
    print("DUTY_SERIAL="+guest_serial(adb,env,name,existing,args.timeout),flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--apk",type=Path)
    p.add_argument("--sdk",help="Android SDK root. Defaults to ANDROID_HOME or ANDROID_SDK_ROOT")
    p.add_argument("--api",type=int,choices=(35,36),default=35)
    p.add_argument("--timeout",type=int,default=360)
    p.add_argument("--install-in-private-sdk",action="store_true")
    p.add_argument("--headless",action="store_true")
    p.add_argument("--inspect-only",action="store_true")
    p.add_argument("--self-test",action="store_true")
    a = p.parse_args()
    if a.self_test:
        self_test()
        return
    if not a.apk or a.timeout<=0:
        p.error("--apk and a positive timeout are required")
    print("Static x86_64 dependencies:",", ".join(inspect(a.apk)),flush=True)
    if not a.inspect_only:
        launch(a)


if __name__=="__main__":
    try:
        main()
    except (ValueError, OSError, sp.SubprocessError, struct.error, zipfile.BadZipFile) as e:
        print("AVD unavailable:",e,file=sys.stderr)
        sys.exit(2)
