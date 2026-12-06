"""Start a stack, create one, and copy the default stack's sign-ins into another (wf.py start | instance | cookies).

A stack is an automation Chrome with its own profile, plus its driver (instance.py says which stack and where its
state lives). The watchdog and desk.py are shared by every stack and started once.

Cookie sync copies the sign-in cookies of a few domains (machine.json "cookie_domains", default webflow.com) from the
source stack's Chrome (machine.json "cookie_source", default "default") into this stack's Chrome, through each stack's
own driver, so neither Chrome ever gets a second client. It runs on demand only: after `start`, and when a command of
this stack meets a sign-in page (`python wf.py cookies sync`, then repeat). It adds and updates, never deletes, and
never copies bot-protection or tracking cookies: PerimeterX ties its cookies to one browser, so carrying them over
could flag both Chromes. Cookie values never leave memory: they are not printed, logged or written to disk."""
import base64, json, os, re, shutil, socket, subprocess, sys, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import instance

DETACHED = 0x00000008 | 0x00000200 | 0x08000000  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP | CREATE_NO_WINDOW
CHROME_FLAGS = ["--no-first-run", "--window-size=1600,1000", "--disable-accelerated-video-decode",
                "--autoplay-policy=user-gesture-required", "--mute-audio", "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows", "--disable-renderer-backgrounding",
                "--disable-features=CalculateNativeWinOcclusion", "--hide-crash-restore-bubble"]
# Caches and locks are not worth copying into a new profile (Chrome rebuilds them); everything else is.
SKIP_DIRS = {"cache", "code cache", "gpucache", "dawncache", "dawngraphitecache", "dawnwebgpucache", "grshadercache",
             "graphitedawncache", "shadercache", "component_crx_cache", "optimization_guide_model_store",
             "cachestorage", "crashpad"}
SKIP_FILES = re.compile(r"^(singleton.*|lockfile|lock)$", re.I)
# Never copied: bot protection (PerimeterX binds these to one browser) and analytics/ad trackers.
SKIP_COOKIES = re.compile(r"^(_px|__px|pxcts|_ga|_gid|_gat|_gcl|_fbp|_fbc|_hj|_uet|_rdt|_tw|_clck|_clsk|__stripe|ajs_"
                          r"|lo-|flaretrk|claydar|cb_anonymous|__q_state|_li|li_|__hs|hubspot|intercom|_obref|__obref)",
                          re.I)
THEMES = ["#E8710A", "#0B8043", "#8E24AA", "#1A73E8"]  # one per extra stack, in creation order


def listening(port):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def chrome_exe():
    import winreg
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            k = winreg.OpenKey(root, r"Software\Microsoft\Windows\CurrentVersion\App Paths\chrome.exe")
            return winreg.QueryValue(k, None)
        except OSError:
            pass
    for p in (r"C:\Program Files\Google\Chrome\Application\chrome.exe",
              os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe")):
        if os.path.exists(p):
            return p
    raise RuntimeError("chrome.exe not found")


def _env(name):
    env = dict(os.environ)
    if name == "default":
        env.pop("AITE_INSTANCE", None)
    else:
        env["AITE_INSTANCE"] = name
    return env


def _spawn(args, name, log):
    out = open(instance.path(log, name=name), "a")
    return subprocess.Popen(args, cwd=HERE, env=_env(name), stdout=out, stderr=out, stdin=subprocess.DEVNULL,
                            creationflags=DETACHED)


def _watchdog_up():
    try:
        info = json.load(open(os.path.join(HERE, ".watchdog.json"), encoding="utf-8"))
        import psutil
        return psutil.pid_exists(info["pid"])
    except Exception:
        return False


# ---- driver calls to any stack ----

def call(name, code, label, budget=60):
    """Run a snippet in stack `name`'s driver; returns the reply's result. Raises RuntimeError with the reason."""
    port = instance.ports(name)["driver"]
    try:
        tok = open(instance.path(f".driver-token-{port}", name=name)).read().strip()
    except OSError:
        raise RuntimeError(f"the {name} stack's driver is not started (`python wf.py start` in that stack)")
    req = urllib.request.Request(f"http://127.0.0.1:{port}/exec", data=code.encode("utf-8"), method="POST",
                                 headers={"X-Token": tok, "X-Budget": str(budget), "X-Label": label})
    t0 = time.time()
    while True:
        try:
            r = json.loads(urllib.request.urlopen(req, timeout=budget + 30).read())
        except (urllib.error.URLError, OSError) as e:
            raise RuntimeError(f"the {name} stack's driver is not reachable on :{port} ({getattr(e, 'reason', e)})")
        if r.get("busy") and time.time() - t0 < 150:
            time.sleep(2)
            continue
        if not r.get("ok"):
            raise RuntimeError(f"{name} driver: " + str(r.get("error") or r.get("busy_text") or r)[:400])
        return r.get("result")


# ---- start ----

def start(name=None):
    """Start what isn't running of stack `name`: its Chrome, the shared watchdog and desk.py, its driver; then, for a
    stack other than the default, copy the sign-ins from its cookie source. Returns 0 or prints why not and returns 3."""
    name = instance.NAME if name is None else name
    m, p = instance.machine(name), instance.ports(name)
    if os.path.exists(os.path.join(HERE, "STOP")):
        print("STOP exists (the watchdog stopped the automation Chromes): tell the user; never delete it yourself")
        return 3
    if not _watchdog_up():
        _spawn([sys.executable, "-u", os.path.join(HERE, "watchdog.py"), "50"], "default", "watchdog.out")
        print("watchdog: started")
    try:
        import desk
        desk.ensure()
    except Exception as e:
        print(f"desk: not started ({e})")
    if listening(p["cdp"]):
        print(f"Chrome :{p['cdp']}: already running")
    else:
        prof = instance.profile(name)
        args = [chrome_exe(), f"--user-data-dir={prof}", f"--remote-debugging-port={p['cdp']}"]
        args += list(m.get("chrome_args") or []) + CHROME_FLAGS
        if m.get("window_name"):
            args.append(f"--window-name={m['window_name']}")
        subprocess.Popen(args + ["about:blank"], close_fds=True, creationflags=0x00000008 | 0x00000200)
        end = time.time() + 20
        while not listening(p["cdp"]):
            if time.time() > end:
                print(f"Chrome :{p['cdp']} did not come up")
                return 3
            time.sleep(0.3)
        print(f"Chrome :{p['cdp']}: started ({m.get('window_name') or 'default profile'})")
    if listening(p["driver"]):
        print(f"driver :{p['driver']}: already running")
    else:
        _spawn([sys.executable, "-u", os.path.join(HERE, "driver.py")], name, "driver.out")
        end = time.time() + 20
        while not listening(p["driver"]):
            if time.time() > end:
                print(f"driver :{p['driver']} did not come up: see {instance.path('driver.out', name=name)}")
                return 3
            time.sleep(0.3)
        time.sleep(1)
        print(f"driver :{p['driver']}: started")
    if name != "default":
        try:
            print(cookie_sync(name))
        except RuntimeError as e:
            print(f"cookie sync skipped: {e}")
    return 0


# ---- cookies ----

_EXPORT = """
import re
D = {domains}
skip = re.compile({skip!r})
result = [c for c in context.cookies()
          if any(c["domain"].lstrip(".").lower().endswith(d) for d in D) and not skip.match(c["name"])]
"""

_IMPORT = """
import base64, json
ck = json.loads(base64.b64decode({blob!r}).decode("utf-8"))
for c in ck:
    if c.get("expires", -1) in (-1, None):
        c.pop("expires", None)  # session cookie
before = {{(c["name"], c["domain"], c["path"]) for c in context.cookies()}}
context.add_cookies(ck)
result = {{"copied": len(ck), "new": len({{(c["name"], c["domain"], c["path"]) for c in ck}} - before)}}
"""


def cookie_sync(name=None):
    """Copy the sign-in cookies from the cookie source into stack `name` (default: this one). Returns one line."""
    name = instance.NAME if name is None else name
    if name == "default":
        raise RuntimeError("the default stack is the source of the sign-ins; run this in another stack "
                           "(AITE_INSTANCE=<name> python wf.py cookies sync)")
    m = instance.machine(name)
    src = m.get("cookie_source") or "default"
    domains = [d.lower().lstrip(".") for d in (m.get("cookie_domains") or ["webflow.com"])]
    ck = call(src, _EXPORT.format(domains=json.dumps(domains), skip=SKIP_COOKIES.pattern), "cookie sync: export", 30)
    if not ck:
        raise RuntimeError(f"the {src} stack has no sign-in cookies for {', '.join(domains)}: sign in there first")
    blob = base64.b64encode(json.dumps(ck).encode("utf-8")).decode()
    r = call(name, _IMPORT.format(blob=blob), "cookie sync: import", 30)
    return (f"cookie sync: {r['copied']} sign-in cookies for {', '.join(domains)} copied from {src} to {name} "
            f"({r['new']} new); bot-check and tracking cookies left alone")


# ---- create ----

def _copy_profile(src, dst):
    """Copy a Chrome profile without its caches and locks. Files Chrome holds open are skipped and counted."""
    skipped = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d.lower() not in SKIP_DIRS]
        rel = os.path.relpath(root, src)
        os.makedirs(os.path.join(dst, rel), exist_ok=True)
        for f in files:
            if SKIP_FILES.match(f):
                continue
            try:
                shutil.copy2(os.path.join(root, f), os.path.join(dst, rel, f))
            except OSError:
                skipped += 1
    return skipped


def _varint(n):
    out = b""
    while True:
        b, n = n & 0x7F, n >> 7
        out += bytes([b | (0x80 if n else 0)])
        if not n:
            return out


def style_profile(prof, title, color):
    """Give a profile Chrome's own theme colour and a name, so its windows can be told apart at a glance. Chrome
    must not be running on it. The theme is Chrome's ThemeSpecifics protobuf: user_color_theme {color, tonal spot}."""
    argb = 0xFF000000 | int(color.lstrip("#"), 16)
    spec = (_varint(1 << 3) + _varint(0) + _varint(2 << 3) + _varint(0) + _varint(9 << 3) + _varint(1)
            + _varint((10 << 3) | 2))
    inner = _varint(1 << 3) + _varint(argb) + _varint(2 << 3) + _varint(1)
    spec += _varint(len(inner)) + inner
    pp = os.path.join(prof, "Default", "Preferences")
    if os.path.exists(pp):
        p = json.load(open(pp, encoding="utf-8"))
        theme = p.setdefault("browser", {}).setdefault("theme", {})
        theme["saved_local_theme"] = base64.b64encode(spec).decode()
        theme["user_color2"] = argb - (1 << 32)
        p.setdefault("profile", {})["name"] = title
        json.dump(p, open(pp, "w", encoding="utf-8"))
    lp = os.path.join(prof, "Local State")
    if os.path.exists(lp):
        ls = json.load(open(lp, encoding="utf-8"))
        for v in (ls.get("profile", {}).get("info_cache") or {}).values():
            v["name"], v["is_using_default_name"] = title, False
        json.dump(ls, open(lp, "w", encoding="utf-8"))


def create(name, src="default"):
    """instances/<name>/: a copy of `src`'s Chrome profile, styled, with its own ports. Returns one line per step."""
    name = name.strip().lower()
    if not re.fullmatch(r"[a-z][a-z0-9_-]{0,20}", name) or name == "default":
        raise RuntimeError("an instance name is lowercase letters, digits, - or _, and not 'default'")
    mpath = instance.path("machine.json", name=name)
    if os.path.exists(mpath):
        raise RuntimeError(f"instance {name} exists ({mpath})")
    taken = {instance.ports(n)["cdp"] for n in instance.names()}
    k = 1
    while 9222 + 100 * k in taken:
        k += 1
    ports = {"cdp": 9222 + 100 * k, "driver": 8765 + 100 * k, "relay": 8770 + 100 * k}
    busy = [str(v) for v in ports.values() if listening(v)]
    if busy:
        raise RuntimeError(f"port(s) {', '.join(busy)} are in use; free them or edit the ports by hand")
    prof = instance.profile(name)
    os.makedirs(prof, exist_ok=True)
    lines = []
    skipped = _copy_profile(instance.profile(src), prof)
    lines.append(f"profile copied from {src}" + (f" ({skipped} files held open by its Chrome were skipped; "
                                                  "`start` copies the sign-ins through the drivers)" if skipped else ""))
    color = THEMES[(k - 1) % len(THEMES)]
    style_profile(prof, name.upper(), color)
    lines.append(f"styled: theme {color}, window title {name.upper()}")
    m = {"ports": ports, "window_name": name.upper(), "theme_color": color, "cookie_source": src,
         "cookie_domains": ["webflow.com"]}
    json.dump(m, open(mpath, "w", encoding="utf-8"), indent=1)
    lines.append(f"instance {name}: Chrome :{ports['cdp']}, driver :{ports['driver']}, relay :{ports['relay']} "
                 f"({mpath}). Start it: AITE_INSTANCE={name} python wf.py start")
    return lines
