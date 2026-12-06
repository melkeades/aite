"""Watch the RTX 4090 (nvidia-smi index 1) per process. Kill the automation Chromes (every stack's chrome-profile,
the ones live.py starts and hand.py's sign-in windows) only when its own processes use the 4090: any video decode, or SM load over LIMIT%, for 3 samples in a row.
Load from other apps is logged with the process name but never kills our Chrome.
On a kill, write STOP; driver.py turns it into an error (x.py exit code 3) on the next call.
`python watchdog.py --test-kill` kills the automation Chrome and writes STOP, to test that error path.
`python watchdog.py --pids` prints the automation Chrome pids it would watch, and exits.
While running it keeps .watchdog.json ({pid, marks}): hand.py refuses to start a window the watchdog doesn't cover.

Cheap by design, because it runs all day next to the user's work (23 Nov): it reads the GPU through nvml.dll in this
process (~3 ms of CPU a sample) and lists processes with one Toolhelp snapshot (~20 ms). It used to start
`nvidia-smi pmon` every sample (1.7 s of CPU each, back to back, so most of a core around the clock) and PowerShell +
WMI every 5th sample (0.6 s each), which made the whole machine micro-stutter while the stack was up. psutil's
process_iter with ppid is no substitute: ppid() takes a full system snapshot per process (541 processes: 11 s).
Without the NVML per-process call (drivers older than 550) it falls back to nvidia-smi."""
import ctypes, ctypes.wintypes as wt, subprocess, time, os, sys, json

HERE = os.path.dirname(os.path.abspath(__file__))
LIMIT = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 5
STOP = os.path.join(HERE, "STOP")
LOG = os.path.join(HERE, "gpu.log")
import instance  # one watchdog guards the automation Chrome of every stack (instance.py)
LIVE_MARK = "--aite-live"  # live.py starts its own Chromes with this switch
HAND_MARK = "--aite-hand"  # hand.py starts its sign-in Chromes with this one
MARKS = ["chrome-profile", LIVE_MARK, HAND_MARK]
INFO = os.path.join(HERE, ".watchdog.json")


class _PE(ctypes.Structure):  # PROCESSENTRY32W
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wt.DWORD), ("cntThreads", wt.DWORD),
                ("th32ParentProcessID", wt.DWORD), ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


_k32 = ctypes.WinDLL("kernel32", use_last_error=True)
_k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
_k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
_k32.Process32FirstW.argtypes = _k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(_PE)]
_k32.CloseHandle.argtypes = [wt.HANDLE]
NAMES = {}  # pid -> exe name, from the last snapshot (for the "others" in gpu.log)


def processes():
    """[(pid, ppid, exe name)] of every process, from one Toolhelp snapshot (~20 ms for ~550 processes)."""
    snap = _k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    if snap in (None, wt.HANDLE(-1).value):
        raise OSError(f"CreateToolhelp32Snapshot failed: {ctypes.get_last_error()}")
    out, e = [], _PE()
    e.dwSize = ctypes.sizeof(_PE)
    try:
        ok = _k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.append((e.th32ProcessID, e.th32ParentProcessID, e.szExeFile))
            ok = _k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        _k32.CloseHandle(snap)
    return out


def automation_pids():
    """Chrome processes started with our profile or by live.py, plus all their descendants (gpu/renderer/utility)."""
    import psutil
    allp = processes()
    rows = [r for r in allp if r[2].lower() == "chrome.exe"]
    NAMES.clear()
    NAMES.update((r[0], r[2]) for r in allp)
    ours = set()
    for pid, _, _ in rows:
        try:
            line = " ".join(psutil.Process(pid).cmdline())  # ~0.1 ms each; only chrome.exe processes are asked
        except Exception:
            continue
        if instance.is_automation_cmdline(line) or LIVE_MARK in line or HAND_MARK in line:
            ours.add(pid)
    while True:
        kids = {r[0] for r in rows if r[1] in ours} - ours
        if not kids:
            return ours
        ours |= kids


class _Util(ctypes.Structure):  # nvmlUtilization_t
    _fields_ = [("gpu", ctypes.c_uint), ("memory", ctypes.c_uint)]


class _ProcUtil(ctypes.Structure):  # nvmlProcessUtilizationInfo_v1_t
    _fields_ = [("timeStamp", ctypes.c_ulonglong), ("pid", ctypes.c_uint), ("smUtil", ctypes.c_uint),
                ("memUtil", ctypes.c_uint), ("encUtil", ctypes.c_uint), ("decUtil", ctypes.c_uint),
                ("jpgUtil", ctypes.c_uint), ("ofaUtil", ctypes.c_uint)]


class _ProcsUtil(ctypes.Structure):  # nvmlProcessesUtilizationInfo_t
    _fields_ = [("version", ctypes.c_uint), ("processSamplesCount", ctypes.c_uint),
                ("lastSeenTimeStamp", ctypes.c_ulonglong), ("procUtilArray", ctypes.POINTER(_ProcUtil))]


class Nvml:
    """The 4090 through nvml.dll, in this process: what `nvidia-smi --query-gpu` and `nvidia-smi pmon -c 1` returned,
    for ~3 ms of CPU instead of ~1.8 s. Each sample covers the per-process samples since the previous one."""
    NOT_FOUND = 6  # no process used the GPU since lastSeenTimeStamp

    def __init__(self, index=1):
        self.nv = ctypes.CDLL("nvml.dll")
        if not hasattr(self.nv, "nvmlDeviceGetProcessesUtilizationInfo"):
            raise OSError("nvml.dll has no nvmlDeviceGetProcessesUtilizationInfo (driver older than 550)")
        self.check(self.nv.nvmlInit_v2(), "nvmlInit")
        self.dev = ctypes.c_void_p()
        self.check(self.nv.nvmlDeviceGetHandleByIndex_v2(index, ctypes.byref(self.dev)), "nvmlDeviceGetHandleByIndex")
        name = ctypes.create_string_buffer(96)
        self.nv.nvmlDeviceGetName(self.dev, name, 96)
        self.name = name.value.decode(errors="replace")
        self.buf, self.last = (_ProcUtil * 512)(), 0

    @staticmethod
    def check(r, what):
        if r != 0:
            raise RuntimeError(f"{what} failed: NVML error {r}")

    def sample(self):
        u, dec, per = _Util(), ctypes.c_uint(), ctypes.c_uint()
        self.check(self.nv.nvmlDeviceGetUtilizationRates(self.dev, ctypes.byref(u)), "nvmlDeviceGetUtilizationRates")
        self.check(self.nv.nvmlDeviceGetDecoderUtilization(self.dev, ctypes.byref(dec), ctypes.byref(per)),
                   "nvmlDeviceGetDecoderUtilization")
        q = _ProcsUtil(version=ctypes.sizeof(_ProcsUtil) | (1 << 24), processSamplesCount=len(self.buf),
                       lastSeenTimeStamp=self.last, procUtilArray=ctypes.cast(self.buf, ctypes.POINTER(_ProcUtil)))
        r = self.nv.nvmlDeviceGetProcessesUtilizationInfo(self.dev, ctypes.byref(q))
        by_pid = {}
        if r != self.NOT_FOUND:
            self.check(r, "nvmlDeviceGetProcessesUtilizationInfo")
            for s in self.buf[:q.processSamplesCount]:
                self.last = max(self.last, s.timeStamp)
                sm, d = by_pid.get(s.pid, (0, 0))
                by_pid[s.pid] = (max(sm, s.smUtil), max(d, s.decUtil))
        procs = [(pid, sm, d, NAMES.get(pid) or _name(pid)) for pid, (sm, d) in by_pid.items()]
        return u.gpu, dec.value, procs


def _name(pid):
    try:
        import psutil
        return psutil.Process(pid).name()
    except Exception:
        return "?"


_NVML = None


def sample():
    """Return (total util, total decode, [(pid, sm, dec, name)]) for the 4090: NVML in this process, or nvidia-smi
    when this driver's nvml.dll lacks the per-process call. An NVML error drops the handle, so the next sample
    starts it again (a driver reset); it still counts as a failed sample."""
    global _NVML
    if _NVML is None:
        try:
            _NVML = Nvml(1)
        except OSError as e:
            _NVML = False
            with open(LOG, "a") as f:
                f.write(f"{time.strftime('%H:%M:%S')} NVML unavailable ({e}); using nvidia-smi (heavy on CPU)\n")
    if _NVML:
        try:
            return _NVML.sample()
        except Exception:
            _NVML = None
            raise
    return sample_smi()


def sample_smi():
    tot = subprocess.run(["nvidia-smi", "-i", "1", "--query-gpu=utilization.gpu,utilization.decoder",
                          "--format=csv,noheader,nounits"], capture_output=True, text=True).stdout.strip()
    util, dec = (int(x) for x in tot.split(","))
    out = subprocess.run(["nvidia-smi", "pmon", "-i", "1", "-c", "1", "-s", "u"],
                         capture_output=True, text=True).stdout
    procs = []
    for line in out.splitlines():
        p = line.split()
        if len(p) < 10 or p[0].startswith("#"):
            continue
        n = lambda v: int(v) if v.isdigit() else 0
        procs.append((int(p[1]), n(p[3]), n(p[6]), " ".join(p[9:])))
    return util, dec, procs


def kill_chrome():
    pids = automation_pids()
    if pids:
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Stop-Process -Force -Id " + ",".join(map(str, pids))], capture_output=True)


if "--test-kill" in sys.argv:
    kill_chrome()
    open(STOP, "w").write(f"TEST kill (watchdog.py --test-kill) at {time.strftime('%H:%M:%S')}\n")
    print("test kill done", flush=True)
    sys.exit(0)

if "--pids" in sys.argv:
    print(json.dumps(sorted(automation_pids())))
    sys.exit(0)

with open(INFO, "w", encoding="utf-8") as f:
    json.dump({"pid": os.getpid(), "marks": MARKS, "limit": LIMIT, "at": time.time()}, f)
bad = 0
peak = 0
ours, tick, fails = set(), 0, 0
while not os.path.exists(STOP):
    tick += 1
    try:
        if tick % 5 == 1:
            ours = automation_pids()
        util, dec, procs = sample()
        fails = 0
    except Exception as e:
        # nvidia-smi sometimes returns blank fields; skip the sample, but fail closed if it never recovers
        fails += 1
        with open(LOG, "a") as f:
            f.write(f"{time.strftime('%H:%M:%S')} sample failed ({fails}): {e!r}\n")
        if fails >= 30:
            kill_chrome()
            open(STOP, "w").write(f"watchdog blind: {fails} failed samples in a row, last {e!r} "
                                  f"at {time.strftime('%H:%M:%S')}\n")
            print("STOPPED blind", flush=True)
            break
        time.sleep(1)
        continue
    peak = max(peak, util)
    mine = [p for p in procs if p[0] in ours]
    my_sm = max((p[1] for p in mine), default=0)
    my_dec = max((p[2] for p in mine), default=0)
    others = [f"{p[3]}:{p[0]} sm={p[1]} dec={p[2]}" for p in procs if p[0] not in ours and (p[1] or p[2])]
    if tick % 600 == 1:  # keep the log bounded: one previous file of up to 20 MB (the line below recreates gpu.log)
        try:
            if os.path.getsize(LOG) > 20_000_000:
                os.replace(LOG, LOG + ".1")
        except OSError:
            pass
    with open(LOG, "a") as f:
        f.write(f"{time.strftime('%H:%M:%S')} util={util} dec={dec} ours(sm={my_sm} dec={my_dec})"
                + (f" others: {'; '.join(others)}" if others else "") + "\n")
    bad = bad + 1 if (my_dec > 0 or my_sm > LIMIT) else 0
    if bad >= 3:
        kill_chrome()
        open(STOP, "w").write(f"automation Chrome used the 4090: sm={my_sm} dec={my_dec} "
                              f"pids={[p[0] for p in mine]} at {time.strftime('%H:%M:%S')}\n")
        print("STOPPED", my_sm, my_dec, flush=True)
        break
    time.sleep(1)
try:
    os.remove(INFO)
except OSError:
    pass
print("watchdog exit, peak", peak, flush=True)
