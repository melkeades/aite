r"""One entry point for the aite tools, so a shim on PATH can run them from any folder and any shell:

    aite wf ARGS          wf.py                aite x ARGS        x.py (a snippet file, or the snippet on stdin)
    aite wb ARGS          wb.py                aite hand ARGS     hand.py
    aite live ARGS        wf.py live           aite py SCRIPT ARGS   any Python script, with this Python (skill scripts)
    aite cdp ARGS         safari\cdp.ps1 (Windows PowerShell)
    aite desk ARGS        desk.py              aite doc NAME [HEADING]   print a doc: agents, readme, reference, safari
    aite connect [URL]    connect.py (a Claude connector sign-in through this stack's Chrome)

Environment without shell syntax: leading KEY=VALUE words set variables for the run, the same in PowerShell, Bash and
zsh, e.g. `aite live SECTIONS_DIR=work --fresh scan.py`. PYTHONIOENCODING is always utf-8.

The shims: Windows C:\bin\path\aite.cmd and its Git Bash twin `aite` (default stack); WSL /usr/local/bin/aite (sets
AITE_INSTANCE and turns Linux paths into Windows ones, also in KEY=VALUE, before calling Windows Python). Relative
paths stay relative to the caller's folder."""
import os, re, runpy, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TOOLS = {"wf": "wf.py", "x": "x.py", "wb": "wb.py", "hand": "hand.py", "live": "wf.py", "desk": "desk.py", "py": None,
         "cdp": None, "doc": None, "connect": "connect.py"}
SKILLS = os.environ.get("AITE_SKILLS") or os.path.join(os.path.expanduser("~"), ".claude", "skills")
DOCS = {"agents": os.path.join(HERE, "AGENTS.md"), "readme": os.path.join(HERE, "README.md"),
        "reference": os.path.join(HERE, "REFERENCE.md"), "safari": os.path.join(HERE, "..", "safari", "README.md"),
        "tooling": os.path.join(SKILLS, "webflow-build", "tooling.md")}
# wf.py's own commands work without the "wf": aite status = aite wf status
WF_COMMANDS = {"sync", "pages", "find", "set", "qa", "read", "run", "status", "close", "start", "manual", "instance",
               "cookies", "mode"}
USAGE = """usage: aite [KEY=VALUE ...] TOOL ARGS        (KEY=VALUE sets a variable for the run; any shell)
  aite wf ARGS        wf.py: status, sync, pages, find, set, qa, read, run, start, manual, instance, cookies
                      (those also work without "wf": aite status, aite pages SITE)
  aite live ARGS      published pages, captures (--shots DIR --widths 390 URL|PATH), live scripts
  aite x [FILE]       a driver snippet (a file, or on stdin)      aite wb ARGS    one Designer API call
  aite hand ARGS      sign-in windows (open, status, park, run, list, close)
  aite py SCRIPT      any Python script with the pipeline's Python (skill scripts)
  aite cdp ARGS       iPhone Safari CDP (safari/cdp.ps1)          aite desk ARGS  the automation desktop
  aite connect [URL]  sign a Claude connector in through this stack's Chrome, hand it to this stack's Claude app
  aite doc NAME [HEADING]   docs: agents, readme, reference, safari, tooling"""


def doc(args):
    """Print a doc whole, or only the section under the first heading that contains HEADING (to the next heading of
    the same or a higher level)."""
    if not args or args[0].lower() not in DOCS:
        print("usage: aite doc " + "|".join(DOCS) + " [HEADING]")
        return 1
    lines = open(DOCS[args[0].lower()], encoding="utf-8").read().splitlines()
    if len(args) < 2:
        print("\n".join(lines))
        return 0
    want = " ".join(args[1:]).lower()
    start = next((i for i, l in enumerate(lines) if l.startswith("#") and want in l.lower()), None)
    if start is None:
        print(f"no heading containing {want!r}; headings: " + " | ".join(l for l in lines if l.startswith("#")))
        return 1
    level = len(lines[start]) - len(lines[start].lstrip("#"))
    end = next((j for j in range(start + 1, len(lines)) if lines[j].startswith("#")
                and len(lines[j]) - len(lines[j].lstrip("#")) <= level), len(lines))
    print("\n".join(lines[start:end]))
    return 0


def main(argv):
    os.environ["PYTHONIOENCODING"] = "utf-8"
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    args = list(argv)
    env_re = re.compile(r"^[A-Z_][A-Z0-9_]*=")
    while args and env_re.match(args[0]):  # aite KEY=V wf ...
        k, v = args.pop(0).split("=", 1)
        os.environ[k] = v
    if args and args[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if args and args[0] in WF_COMMANDS:
        args.insert(0, "wf")
    if not args or args[0] not in TOOLS:
        print(USAGE)
        return 1
    tool = args.pop(0)
    while args and env_re.match(args[0]):  # aite live KEY=V ...
        k, v = args.pop(0).split("=", 1)
        os.environ[k] = v
    if tool == "doc":
        return doc(args)
    if tool == "cdp":
        ps1 = os.path.join(os.path.dirname(HERE), "safari", "cdp.ps1")
        return subprocess.call(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", ps1] + args)
    if tool == "py":
        if not args:
            print("usage: aite py SCRIPT.py ARGS")
            return 1
        script = os.path.abspath(args.pop(0))
    else:
        script = os.path.join(HERE, TOOLS[tool])
        if tool == "live":
            args = ["live"] + args
        sys.path.insert(0, HERE)
    sys.argv = [script] + args
    sys.path.insert(0, os.path.dirname(script))
    try:
        runpy.run_path(script, run_name="__main__")
    except SystemExit as e:
        return e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
