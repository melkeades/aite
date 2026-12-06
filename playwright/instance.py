"""Which automation stack (instance) a process belongs to, and where that stack keeps its state.

Several stacks can run side by side on this machine, each with its own automation Chrome, driver and relay, so two
agents (for example two Claude accounts) can work in parallel:

    default   AITE_INSTANCE unset: the original stack. State in this folder, ports 9222 / 8765 / 8770.
    <name>    AITE_INSTANCE=<name>: state in instances/<name>/ (git-ignored), ports from its machine.json.

Per stack: chrome-profile/, MANUAL, the driver and relay tokens, activity.log, .session-windows.json, driver.out.
Shared by every stack (one per machine): STOP, gpu.log and .watchdog.json (one watchdog guards every automation
Chrome), desk.py, live.py and hand.py, sites/ and the store (data/).

instances/<name>/machine.json is laid over the default machine.json, e.g.
    {"ports": {"cdp": 9322, "driver": 8865, "relay": 8870}, "window_name": "CORP", "theme_color": "#E8710A",
     "cookie_source": "default", "cookie_domains": ["webflow.com"]}
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
INSTANCES = os.path.join(HERE, "instances")
NAME = (os.environ.get("AITE_INSTANCE") or "default").strip().lower()
DEFAULT = NAME == "default"
BASE_PORTS = {"cdp": 9222, "driver": 8765, "relay": 8770}


def state_dir(name=None):
    n = NAME if name is None else name
    return HERE if n == "default" else os.path.join(INSTANCES, n)


STATE = state_dir()


def path(*parts, name=None):
    """A file of this stack's own state (or of stack `name`)."""
    return os.path.join(state_dir(name), *parts)


def _load(p):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def machine(name=None):
    """The default machine.json with the stack's own machine.json laid over it."""
    n = NAME if name is None else name
    m = _load(os.path.join(HERE, "machine.json"))
    if n != "default":
        own = _load(path("machine.json", name=n))
        ports = dict(m.get("ports") or {}, **(own.get("ports") or {}))
        m.update(own)
        m["ports"] = ports
    return m


def ports(name=None):
    """{"cdp", "driver", "relay"} of stack `name` (default: this process's stack)."""
    n = NAME if name is None else name
    p = dict(BASE_PORTS)
    if n != "default":
        p.update(_load(path("machine.json", name=n)).get("ports") or {})
    return p


def names():
    """Every stack on this machine: "default" and each instances/<name>/ that has a machine.json."""
    out = ["default"]
    if os.path.isdir(INSTANCES):
        out += sorted(d for d in os.listdir(INSTANCES) if os.path.isfile(os.path.join(INSTANCES, d, "machine.json")))
    return out


def profile(name=None):
    return path("chrome-profile", name=name)


def profiles_lower():
    """The chrome-profile paths of every stack, lowercased, for matching Chrome command lines."""
    return [profile(n).lower() for n in names()]


def is_automation_cmdline(line):
    """Whether a Chrome command line belongs to the automation Chrome of any stack."""
    low = line.lower()
    return any(p in low for p in profiles_lower())


def label():
    p = ports()
    return f"{NAME} (Chrome :{p['cdp']}, driver :{p['driver']}, relay :{p['relay']})"


if NAME != "default" and not os.path.isfile(path("machine.json")):
    raise SystemExit(f"AITE_INSTANCE={NAME}: no {path('machine.json')}; create it with "
                     f"`python wf.py instance create {NAME}`")
