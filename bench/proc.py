"""Run a program in a job object on an invisible desktop and measure it. Windows, stdlib only.

    python -I proc.py <seconds> [--shot out.png] [--close] -- <command> [args]

runs a program where nobody sees it, prints the titles of its windows once per second
and stops it (and every child process) at the end. --shot saves a picture of its first
window, --close closes its windows the way a user would instead of killing it.

As a module: Proc(cmd, cwd) with sample(), peak(), titles(), shot(), close_windows(), kill().
All numbers cover the whole process tree, so WebView or venv child processes count too.
Only conhost.exe is left out: Windows adds it to every console program started without a console.
"""
import ctypes as C
import ctypes.wintypes as W
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zlib

k32 = C.WinDLL("kernel32", use_last_error=True)
u32 = C.WinDLL("user32", use_last_error=True)
gdi = C.WinDLL("gdi32", use_last_error=True)
psapi = C.WinDLL("psapi", use_last_error=True)
SZ, U64, VP = C.c_size_t, C.c_ulonglong, C.c_void_p


class STARTUPINFO(C.Structure):
    _fields_ = [("cb", W.DWORD), ("r", W.LPWSTR), ("desk", W.LPWSTR), ("title", W.LPWSTR),
                ("n", W.DWORD * 8), ("show", W.WORD), ("r2", W.WORD), ("r3", VP),
                ("hin", VP), ("hout", VP), ("herr", VP)]


class PROCINFO(C.Structure):
    _fields_ = [("hp", VP), ("ht", VP), ("pid", W.DWORD), ("tid", W.DWORD)]


class LIMITS(C.Structure):
    _fields_ = [("t1", C.c_longlong), ("t2", C.c_longlong), ("flags", W.DWORD), ("ws1", SZ), ("ws2", SZ),
                ("active", W.DWORD), ("aff", SZ), ("prio", W.DWORD), ("sched", W.DWORD), ("io", U64 * 6),
                ("plim", SZ), ("jlim", SZ), ("peak_proc", SZ), ("peak_job", SZ)]


class ACCT(C.Structure):
    _fields_ = [("user", C.c_longlong), ("kernel", C.c_longlong), ("p1", C.c_longlong), ("p2", C.c_longlong),
                ("faults", W.DWORD), ("total", W.DWORD), ("active", W.DWORD), ("term", W.DWORD)]


class PMC(C.Structure):
    _fields_ = [("cb", W.DWORD), ("pf", W.DWORD), ("peakws", SZ), ("ws", SZ), ("a", SZ), ("b", SZ), ("c", SZ),
                ("d", SZ), ("pagefile", SZ), ("peakpf", SZ), ("private", SZ)]


class SA(C.Structure):
    _fields_ = [("n", W.DWORD), ("sd", VP), ("inherit", W.BOOL)]


for f in ("CreateJobObjectW", "OpenProcess", "CreateFileW"):
    getattr(k32, f).restype = VP
u32.CreateDesktopW.restype = VP
u32.OpenDesktopW.restype = VP
k32.CreateProcessW.argtypes = [W.LPCWSTR, W.LPWSTR, VP, VP, W.BOOL, W.DWORD, VP, W.LPCWSTR, VP, VP]
k32.QueryInformationJobObject.argtypes = [VP, C.c_int, VP, W.DWORD, VP]
k32.SetInformationJobObject.argtypes = [VP, C.c_int, VP, W.DWORD]
k32.CreateFileW.argtypes = [W.LPCWSTR, W.DWORD, W.DWORD, VP, W.DWORD, W.DWORD, VP]
for lib, f, a in ((k32, "AssignProcessToJobObject", [VP, VP]), (k32, "TerminateJobObject", [VP, W.UINT]),
                  (k32, "CloseHandle", [VP]), (k32, "ResumeThread", [VP]), (k32, "WaitForSingleObject", [VP, W.DWORD]),
                  (k32, "QueryProcessCycleTime", [VP, VP]), (k32, "QueryFullProcessImageNameW", [VP, W.DWORD, W.LPWSTR, VP]), (psapi, "GetProcessMemoryInfo", [VP, VP, W.DWORD]),
                  (k32, "GetExitCodeProcess", [VP, VP]), (u32, "SetThreadDesktop", [VP]),
                  (u32, "PostMessageW", [VP, W.UINT, SZ, SZ]), (u32, "GetWindowTextW", [VP, W.LPWSTR, C.c_int]),
                  (u32, "IsWindowVisible", [VP]), (u32, "GetWindowThreadProcessId", [VP, VP]),
                  (u32, "GetWindowRect", [VP, VP]), (u32, "PrintWindow", [VP, VP, W.UINT])):
    getattr(lib, f).argtypes = a
for lib, f, a in ((u32, "GetDC", [VP]), (gdi, "CreateCompatibleDC", [VP]), (gdi, "SelectObject", [VP, VP]),
                  (gdi, "CreateCompatibleBitmap", [VP, C.c_int, C.c_int])):
    getattr(lib, f).argtypes, getattr(lib, f).restype = a, VP
gdi.GetDIBits.argtypes = [VP, VP, W.UINT, W.UINT, VP, VP, W.UINT]
ENUM = C.WINFUNCTYPE(W.BOOL, VP, VP)
u32.EnumDesktopWindows.argtypes = [VP, ENUM, VP]

DESKTOP = "leanbench"
_desk = None


def desktop():
    global _desk
    if _desk is None:
        _desk = u32.CreateDesktopW(DESKTOP, None, None, 0, 0x10000000, None)
        if not _desk:
            raise C.WinError(C.get_last_error())
    return _desk


def resolve(cmd, cwd):
    """Full path of the program, so .cmd shims and relative paths work."""
    exe = cmd[0]
    local = os.path.join(cwd or ".", exe)
    for c in (local, local + ".exe", local + ".cmd"):
        if os.path.isfile(c):
            exe = os.path.abspath(c)
            break
    else:
        exe = shutil.which(exe) or exe
    if exe.lower().endswith((".cmd", ".bat")):
        return 'cmd.exe /d /s /c "' + subprocess.list2cmdline([exe, *cmd[1:]]) + '"'
    return subprocess.list2cmdline([exe, *cmd[1:]])


class Proc:
    def __init__(self, cmd, cwd=None, log=None):
        desktop()
        self.job = k32.CreateJobObjectW(None, None)
        lim = LIMITS(flags=0x2000)  # kill everything when the job closes
        k32.SetInformationJobObject(self.job, 9, C.byref(lim), C.sizeof(lim))
        sa = SA(C.sizeof(SA), None, True)
        out = k32.CreateFileW(log or "NUL", 0x40000000, 3, C.byref(sa), 2 if log else 3, 0, None)
        nul = k32.CreateFileW("NUL", 0x80000000, 3, C.byref(sa), 3, 0, None)
        si = STARTUPINFO(cb=C.sizeof(STARTUPINFO), desk=DESKTOP, hin=nul, hout=out, herr=out)
        si.n[7] = 0x100
        pi = PROCINFO()
        line = C.create_unicode_buffer(resolve(cmd, cwd))
        self.t0 = time.perf_counter()
        if not k32.CreateProcessW(None, line, None, None, True, 0x4 | 0x08000000, None, cwd, C.byref(si), C.byref(pi)):
            raise C.WinError(C.get_last_error())
        k32.AssignProcessToJobObject(self.job, pi.hp)
        k32.ResumeThread(pi.ht)
        for h in (pi.ht, out, nul):
            k32.CloseHandle(h)
        self.h, self.pid, self.conhost = pi.hp, pi.pid, 0

    def wait(self, seconds=None):
        """True when the program has ended."""
        return k32.WaitForSingleObject(self.h, 0xFFFFFFFF if seconds is None else int(seconds * 1000)) == 0

    def exit_code(self):
        c = W.DWORD()
        k32.GetExitCodeProcess(self.h, C.byref(c))
        return c.value

    def pids(self):
        buf = (C.c_size_t * 1025)()
        k32.QueryInformationJobObject(self.job, 3, buf, C.sizeof(buf), None)
        return list(buf[1:1 + (buf[0] >> 32)])

    def sample(self):
        """{private, working set (bytes), cycles, processes} summed over the tree."""
        priv = ws = cyc = n = 0
        for p in self.pids():
            h = k32.OpenProcess(0x1010, False, p)
            if not h:
                continue
            m, c, name, ln = PMC(), U64(), C.create_unicode_buffer(1024), W.DWORD(1024)
            k32.QueryFullProcessImageNameW(h, 0, name, C.byref(ln))
            known = psapi.GetProcessMemoryInfo(h, C.byref(m), C.sizeof(m))
            if os.path.basename(name.value).lower() == "conhost.exe":
                self.conhost = max(self.conhost, m.peakpf)
                k32.CloseHandle(h)
                continue
            if known:
                priv, ws, n = priv + m.private, ws + m.ws, n + 1
            if k32.QueryProcessCycleTime(h, C.byref(c)):
                cyc += c.value
            k32.CloseHandle(h)
        return {"private": priv, "ws": ws, "cycles": cyc, "processes": n}

    def peak(self):
        lim = LIMITS()
        k32.QueryInformationJobObject(self.job, 9, C.byref(lim), C.sizeof(lim), None)
        return lim.peak_job - self.conhost

    def cpu(self):
        a = ACCT()
        k32.QueryInformationJobObject(self.job, 1, C.byref(a), C.sizeof(a), None)
        return (a.user + a.kernel) / 1e7

    def windows(self):
        mine, found = set(self.pids()), []

        def each(hwnd, _):
            pid = W.DWORD()
            u32.GetWindowThreadProcessId(hwnd, C.byref(pid))
            if pid.value in mine and u32.IsWindowVisible(hwnd):
                buf = C.create_unicode_buffer(512)
                u32.GetWindowTextW(hwnd, buf, 512)
                r = W.RECT()
                u32.GetWindowRect(hwnd, C.byref(r))
                if r.right > r.left and r.bottom > r.top:
                    found.append((hwnd, buf.value, (r.left, r.top, r.right, r.bottom)))
            return True
        u32.EnumDesktopWindows(desktop(), ENUM(each), None)
        return found

    def titles(self):
        return [t for _, t, _ in self.windows() if t]

    def close_windows(self):
        for h, t, _ in self.windows():
            if t:
                u32.PostMessageW(h, 0x10, 0, 0)

    def shot(self, path):
        """Save the first titled window as PNG."""
        for h, t, (l, tp, r, b) in self.windows():
            if t:
                return _on_desktop(lambda: _print_window(h, r - l, b - tp, path))
        return False

    def kill(self):
        k32.TerminateJobObject(self.job, 1)
        k32.WaitForSingleObject(self.h, 5000)
        k32.CloseHandle(self.h)
        k32.CloseHandle(self.job)


def _on_desktop(fn):
    """GDI needs a thread that belongs to the invisible desktop."""
    res = []

    def go():
        u32.SetThreadDesktop(desktop())
        res.append(fn())
    t = threading.Thread(target=go)
    t.start()
    t.join()
    return res and res[0]


def _print_window(hwnd, w, h, path):
    u32.SetProcessDPIAware()
    dc = u32.GetDC(None)
    mem, bmp = gdi.CreateCompatibleDC(dc), gdi.CreateCompatibleBitmap(dc, w, h)
    gdi.SelectObject(mem, bmp)
    u32.PrintWindow(hwnd, mem, 2)
    head = struct.pack("<IiiHHIIiiII", 40, w, -h, 1, 32, 0, 0, 0, 0, 0, 0)
    info, px = C.create_string_buffer(head, 60), C.create_string_buffer(w * h * 4)
    gdi.GetDIBits(mem, bmp, 0, h, px, info, 0)
    raw = px.raw
    rows = bytearray()
    for y in range(h):
        row = raw[y * w * 4:(y + 1) * w * 4]
        rgb = bytearray(w * 3)
        rgb[0::3], rgb[1::3], rgb[2::3] = row[2::4], row[1::4], row[0::4]
        rows += b"\0" + rgb

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(bytes(rows))) + chunk(b"IEND", b""))
    return True


def main():
    i = sys.argv.index("--")
    opts, cmd = sys.argv[1:i], sys.argv[i + 1:]
    log = tempfile.mktemp(suffix=".out")
    p = Proc(cmd, os.getcwd(), log)
    try:
        for s in range(int(float(opts[0]))):
            if p.wait(1):
                print(f"{s + 1}s: program ended, exit code {p.exit_code()}")
                return
            print(f"{s + 1}s: windows {p.titles()}", flush=True)
        if "--shot" in opts:
            out = opts[opts.index("--shot") + 1]
            print("picture:", out if p.shot(out) else "no window found")
        if "--close" in opts:
            p.close_windows()
            print("closed by window, ended:", p.wait(5))
    finally:
        p.kill()
        with open(log, "rb") as f:
            print("output:", f.read(20000).decode("utf8", "replace").strip() or "none")
        os.remove(log)


if __name__ == "__main__":
    main()
