#!/usr/bin/env python3
"""Exercise Wine and its desktop integrations in a disposable X session."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import resource
import shutil
import subprocess
import sys
import time


ROOT = Path(__file__).resolve().parents[1]
PICKER = ROOT / "modules/native-file-picker"
LAB = Path("/tmp/wecom-wine-lab")
DISPLAY = ":177"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def execute(args, ok=(0,), **kw):
    result = subprocess.run(args, timeout=kw.pop("timeout", 40),
                            capture_output=True, text=True, **kw)
    require(result.returncode in ok,
            f"{args[0]} exited {result.returncode}: {result.stderr[-500:]} "
            f"{result.stdout[-200:]}")
    return result.stdout.strip()


def build(name, src, libs, arch="i686", unicode=False):
    target = LAB / (name + ".exe")
    flags = ["-municode"] if unicode else []
    execute([arch + "-w64-mingw32-gcc", "-O2", "-Wall", "-Wextra",
             "-Werror", *flags, src, "-o", target, *libs])
    return target


def winpath(path):
    return "Z:" + str(path).replace("/", "\\")


def rich():
    """The control must show no callback, the candidate must receive DIBs."""
    probe = build("richedit", ROOT / "tests/richedit-native.c",
                  ["-lole32", "-luuid"])
    cmd = ["wine", probe, "--synthetic-xvfb"]
    original = execute(cmd, (1,))
    require("check=0 paste=0 data_dib=0" in original,
            "baseline changed: review the upstream fix")
    dll = "/mnt/riched20.dll"
    bindings = []
    for target in ["/usr/lib/wine/i386-windows/riched20.dll",
                   str(LAB / "prefix/drive_c/windows/syswow64/riched20.dll")]:
        bindings += ["--ro-bind", dll, target]
    candidate = execute(["bwrap", "--bind", "/", "/",
                         "--dev-bind", "/dev", "/dev", *bindings, *cmd])
    require("allow=1 deny=0" in candidate, "callback test failed")
    print("PASS RichEdit", candidate, flush=True)


def picker_case(exe, mode, files, options, index):
    guard = LAB / "picker/guard.exe"
    cmd = [
        sys.executable, str(PICKER / "bridge.py"), "--prefix",
        os.environ["WINEPREFIX"], "--guard", str(guard),
        "--test-exe", winpath(exe), "--test-action",
        "select" if files else "cancel", "--test-filter-index", str(index),
    ]
    for path in files:
        cmd.extend(["--test-file", str(path)])
    with (LAB / "picker.log").open("w+") as log:
        child = subprocess.Popen(cmd, stdout=log, stderr=log)
        try:
            time.sleep(.6)
            require(child.poll() is None, "GTK bridge exited at startup")
            raw = execute(["wine", exe, mode, *options],
                          (0,) if files else (3,), timeout=18)
            data = json.loads(raw)
            expected = "selected" if files else "cancelled"
            require(data["status"] == expected, "wrong dialog result")
            require(sorted(p["path"] for p in data["paths"]) ==
                    sorted(winpath(p) for p in files), "path mismatch")
            require(all(p["exists"] for p in data["paths"]), "missing file")
            if files:
                require(data["filter_index"] == index, "wrong filter")
        except Exception:
            log.seek(0)
            print(log.read()[-700:], file=sys.stderr)
            raise
        finally:
            if child.poll() is None:
                child.terminate()
            child.wait(8)


def picker():
    env = dict(os.environ, WECOM_BUILD_DIR=str(LAB / "picker"))
    execute(["bash", str(PICKER / "build.sh")], env=env)
    pair = module("file_picker", PICKER / "bridge.py")
    pair.verify_dialog_set(
        Path("/"), "wine-11.23-1",
        {"common_dialog_sets": pair.COMMON_DIALOG_SETS},
        lambda p: hashlib.sha256(p.read_bytes()).hexdigest())
    work = Path("/tmp/wecom-picker-test")
    work.mkdir()
    names = [work / p for p in ("中文 甲.txt", "中文 乙.txt")]
    other = Path("/tmp/ascii")
    other.mkdir()
    ascii_names = [other / p for p in ("First 1.txt", "Second 2.txt")]
    for path in names + ascii_names:
        path.write_text("fixture\n")
    count = 0
    for arch in ("i686", "x86_64"):
        exe = build("probe-" + arch, ROOT / "tests/native-file-picker-probe.c",
                    ["-lcomdlg32", "-lole32", "-lshell32", "-luuid"],
                    arch, True)
        for api in ("classic-w", "classic-a", "com"):
            paths = ascii_names if api == "classic-a" else names
            for files, opts in ((paths[:1], []), (paths, ["--multi"]),
                                ([], [])):
                print("Testing", arch, api, len(files), flush=True)
                picker_case(exe, api, files, opts, 1)
                count += 1
        picker_case(exe, "classic-w", names[:1],
                    ["--initial", "Z:\\tmp"], 2)
        count += 1
    print("PASS GTK", count, flush=True)


def desktop():
    from Xlib import X, display
    artifacts = LAB / "desktop"
    env = dict(os.environ, WECOM_BUILD_DIR=str(artifacts))
    execute(["bash", "build.sh"], cwd=ROOT / "modules/desktop", env=env)
    folder = LAB / "测试文件夹 Local"
    folder.mkdir()
    example = folder / "open folder.txt"
    example.write_text("fixture")
    queue = LAB / "state/thunar-queue"
    cmd = [
        sys.executable, artifacts / "launch-existing.py",
        "--prefix", os.environ["WINEPREFIX"], "--state-dir", queue.parent,
        "--artifacts", artifacts, "--managed-session", "--",
        "/usr/bin/wine", "C:\\windows\\explorer.exe", "/select,",
        winpath(example),
    ]
    probe = build("desktop-session", ROOT / "tests/desktop-session.c",
                  ["-luser32"])
    print("Testing private desktop startup and shutdown", flush=True)
    result = execute([*cmd[:-3], probe], timeout=25)
    require("private desktop ready" in result, "desktop did not start")
    print("PASS private desktop exited", flush=True)
    x = display.Display(DISPLAY)
    try:
        execute(cmd, timeout=45)
        require(queue.exists(), "no private folder queue")
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            for w in x.screen().root.query_tree().children:
                try:
                    title = w.get_full_property(x.intern_atom("_NET_WM_NAME"),
                                                X.AnyPropertyType)
                    cls = w.get_wm_class() or []
                    if (title and folder.name.encode() in title.value and
                            "thunar" in str(cls).lower() and
                            w.get_attributes().map_state == X.IsViewable):
                        print("PASS Thunar selected folder", flush=True)
                        return
                except Exception:
                    continue
            time.sleep(.1)
        raise RuntimeError("Thunar did not display the requested folder")
    finally:
        x.close()


def jobs():
    for arch in ("i686", "x86_64"):
        exe = build("job-" + arch, ROOT / "tests/wine-job.c",
                    [], arch, True)
        env = dict(os.environ, WECOM_LAB_JOB="1")
        result = execute(["wine", exe], env=env, timeout=45)
        require("server alive after job close" in result, "Wine job cleanup")
        print("PASS Wine job", arch, flush=True)


def visibility(control):
    # A stock 11.23-1 service must reproduce the bug, not just fail to run.
    expected = ("cycles=10 clips=40 overwrites=20" if control else
                "cycles=10 clips=0 overwrites=0")
    for arch in ("i686", "x86_64"):
        probe = build("visibility-" + arch, ROOT / "tests/wine-visibility.c",
                      ["-lgdi32", "-luser32"], arch, True)
        result = execute(["wine", probe, "--synthetic-xvfb"],
                         (1,) if control else (0,))
        require(result == expected,
                f"unexpected visibility result for {arch}: {result}")
        label = "stock" if control else "fixed"
        print("PASS Wine visibility", label, arch, result, flush=True)


def camera():
    exe = build("camera", ROOT / "tests/camera-preview.c",
                ["-lstrmiids", "-lole32", "-luuid", "-lgdi32", "-luser32"])
    env = dict(os.environ, WECOM_TEST_CAMERA_PREVIEW="1")
    out = execute(["wine", exe, "--preview-only"], env=env, timeout=20)
    require("valid_null_pUnk=1" in out and "local preview frames=" in out,
            "missing camera result")
    print(out, flush=True)
    print("PASS local preview", flush=True)


def inner():
    if (os.environ.get("DISPLAY") != DISPLAY or
            os.environ.get("HOME") != str(LAB) or
            os.environ.get("WINEPREFIX") != str(LAB / "prefix") or
            not Path("/mnt/tools/wine_smoke.py").samefile(__file__)):
        raise RuntimeError("refusing to use an existing desktop")
    os.umask(0o077)
    LAB.mkdir(mode=0o700)
    Path(os.environ["XDG_RUNTIME_DIR"]).chmod(0o700)
    x = module("display_safety", ROOT / "modules/xim-reconnect/run_tests.py")
    # We are already in the launcher's private network and /tmp mount.
    os.environ.pop("DISPLAY")
    x.ensure_display_unused(177)
    xvfb = subprocess.Popen(
        ["/mnt/Xvfb", DISPLAY, "-noreset", "-nolisten", "tcp",
         "-extension", "GLX", "-screen", "0", "1440x900x24"])
    try:
        x.wait_for_xvfb(xvfb, 177)
        os.environ["DISPLAY"] = DISPLAY
        execute(["wineboot", "--init"], timeout=90)
        execute(["wineserver", "-w"])
        x.wait_for_xvfb(xvfb, 177)
        if os.environ.get("WECOM_LAB_PREVIEW") == "1":
            camera()
            return
        if os.environ.get("WECOM_LAB_VISIBILITY") == "control":
            visibility(control=True)
            return
        if os.environ.get("WECOM_LAB_VISIBILITY") == "only":
            visibility(control=False)
            return
        desktop()
        if os.environ.get("WECOM_LAB_DESKTOP_ONLY") == "1":
            return
        rich()
        execute(["wineserver", "-w"])
        subprocess.run(["wineserver", "-p60"], check=True, timeout=5,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        subprocess.run(["wine", "cmd", "/c", "exit"], check=True, timeout=30,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        x.wait_for_xvfb(xvfb, 177)
        jobs()
        visibility(control=False)
        picker()
    finally:
        # All Wine resources are in this one disposable namespace.
        if xvfb.poll() is None:
            xvfb.terminate()
            xvfb.wait(5)


def paired_bindings():
    builder = module("source_build", ROOT /
                     "modules/clipboard/riched20/source_build.py")
    require(execute(["wine", "--version"]) == "wine-11.23",
            "the checked runtime must be Wine 11.23")
    manager = module("manager", ROOT / "tools/manager.py")
    server = builder.component("wineserver")
    dll = builder.component("riched20.dll")
    modules = manager.modules()
    manager.check_targets(modules["wine-server"], {}, server.parent)
    rich_source = Path("/usr/lib/wine/i386-windows/riched20.dll")
    pairs = modules["clipboard"]["bindings"][0]["sha256_pairs"]
    require(pairs.get(manager.digest(rich_source)) == manager.digest(dll),
            "unsupported RichEdit input/output pair")
    return ["--ro-bind", str(server), "/usr/bin/wineserver",
            "--ro-bind", str(dll), "/mnt/riched20.dll"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--xvfb", default=shutil.which("Xvfb"))
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--preview-camera", type=Path, metavar="QCAP",
                      help="only preview /dev/video0 with a built qcap.so")
    mode.add_argument("--desktop-only", action="store_true",
                      help="test only the desktop on the unmodified runtime")
    mode.add_argument("--visibility-only", action="store_true",
                      help="compare stock and fixed child window painting")
    args = parser.parse_args()
    if not args.xvfb:
        parser.error("install Xvfb or specify --xvfb")
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    bindings = [] if args.desktop_only else paired_bindings()
    env = dict(PATH="/usr/bin:/bin", HOME=str(LAB),
               LANG="C.UTF-8", LC_ALL="C.UTF-8", NO_AT_BRIDGE="1",
               XDG_RUNTIME_DIR="/tmp/lab-run", DISPLAY=DISPLAY,
               XDG_CONFIG_HOME=str(LAB / "config"), GDK_BACKEND="x11",
               WINEPREFIX=str(LAB / "prefix"), WINEDEBUG="-all",
               WINEDLLOVERRIDES="mscoree,mshtml,winewayland.drv=d;"
                                "winebth.sys=d;winemenubuilder.exe=d",
               LIBGL_ALWAYS_SOFTWARE="1", GALLIUM_DRIVER="llvmpipe",
               GIO_USE_VFS="local")
    mesa = Path("/usr/share/glvnd/egl_vendor.d/50_mesa.json")
    if mesa.is_file():
        env["__EGL_VENDOR_LIBRARY_FILENAMES"] = str(mesa)
    cmd = ["bwrap", "--die-with-parent", "--unshare-pid", "--unshare-net",
           "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc",
           "--tmpfs", "/mnt", "--ro-bind", str(ROOT / "tools"), "/mnt/tools",
           "--ro-bind", str(ROOT / "modules"), "/mnt/modules",
           "--ro-bind", str(ROOT / "tests"), "/mnt/tests",
           "--ro-bind", str(Path(args.xvfb).resolve()), "/mnt/Xvfb"]
    inner_cmd = [
        "--tmpfs", "/home", "--tmpfs", "/run", "--tmpfs", "/tmp",
        "--dir", "/tmp/.X11-unix", "--dir", "/tmp/lab-run",
        "--tmpfs", "/var/lib/xkb",
        "--chdir", "/tmp", "dbus-run-session", "--",
        "/usr/bin/python3", "-B", "/mnt/tools/wine_smoke.py", "--inner",
    ]
    if args.desktop_only:
        env["WECOM_LAB_DESKTOP_ONLY"] = "1"
    if args.preview_camera:
        cam = args.preview_camera.resolve(strict=True)
        require(cam.name == "qcap.so", "specify the built qcap.so")
        check = module("cam", ROOT / "modules/camera/launch-existing.py")
        check.verify_profile(cam.parent, check.fingerprints())
        device = "/dev/video0"
        require(Path(device).is_char_device(), "no local camera")
        bindings += [
            "--dev-bind", device, device, "--ro-bind", str(cam),
            "/usr/lib/wine/x86_64-unix/qcap.so",
        ]
        env["WECOM_LAB_PREVIEW"] = "1"
    elif not args.desktop_only:
        # Never share a prefix or an already-running server across the pair.
        control = dict(env, WECOM_LAB_VISIBILITY="control")
        subprocess.run(cmd + inner_cmd, env=control, check=True, timeout=180)
        if args.visibility_only:
            env["WECOM_LAB_VISIBILITY"] = "only"
    return subprocess.run(cmd + bindings + inner_cmd, env=env,
                          timeout=300).returncode


if __name__ == "__main__":
    if sys.argv[1:] == ["--inner"]:
        inner()
    else:
        sys.exit(main())
