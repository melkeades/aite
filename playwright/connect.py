r"""Sign a Claude connector (Webflow MCP and the like) in through this stack's automation Chrome, and hand the result to
this stack's Claude desktop app.

    aite connect              # from the shell of the stack whose Claude app is waiting
    aite connect URL          # the sign-in URL by hand (the oauth/authorize address the Claude app opened)

Why: the Webflow sign-in lives in the automation Chrome, but a connector's sign-in ends on claude.ai's "One last check"
page, whose button opens a claude:// link, and that link is what finishes the connection, in whichever app receives
it. Windows gives every claude:// link to the Windows Claude app, so a second Claude app (the corp one in WSL) waits
forever. This command:

1. Takes the sign-in URL: the oauth/authorize address the Claude app opens when you click Connect on a connector. In
   WSL, aite-browser (shims/aite-browser, the distro's default browser) catches exactly those and runs
   `aite connect URL` itself, so clicking Connect is all it takes; every other link goes to Linux Chrome.
2. Opens it in a new tab of this stack's Chrome (left where it is: on the automation desktop) and waits, up to 10
   minutes, while you finish the sign-in there. Stop at "One last check": don't click its button.
3. Reads the claude:// link from that page, sends the page's own click report, and opens the link in this stack's
   Claude app: "claude_app" in the stack's machine.json, {"wsl": DISTRO, "command": LAUNCHER} for an app in WSL;
   without it, the Windows default handler. The link is never printed (it holds a one-time ticket).

A "One last check" page already open in the stack's Chrome is handed over at once (step 3 only).
Exit codes: 0 handed over, 1 nothing to do or a step failed, 3 the stack is down, 4 timed out waiting."""
import json, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import instance  # noqa: E402
import wf  # noqa: E402

CALLBACK = "claude.ai/api/mcp/auth_callback"
AUTHORIZE = re.compile(r"https://[^/?#\s]+(/[^?#\s]*)?/authorize\?([^#\s]*&)?"
                       r"redirect_uri=https%3A%2F%2Fclaude\.ai%2Fapi%2Fmcp%2Fauth_callback(&\S*)?$")
WAIT = int(os.environ.get("AITE_CONNECT_WAIT") or 600)  # seconds

# Snippets run in the driver (the stack's only Playwright client).
FIND = r"""
import re
result = None
for p in context.pages:
    if 'claude.ai/api/mcp/auth_callback' in p.url:
        try:
            src = p.evaluate("() => [...document.scripts].map(s => s.textContent).join('\\n')")
        except Exception:
            continue
        m = re.search(r'var link="(claude://[^"]+)"', src)
        if m:
            rep = re.search(r'var report="([^"]+)"', src)
            if rep:  # the report the button itself sends on click; keepalive outlives the navigation below
                p.evaluate("r => fetch(r, {keepalive: true, credentials: 'include'}).then(() => 1, () => 0)", rep.group(1))
            result = m.group(1).encode().decode('unicode_escape')
            p.goto('about:blank')  # the ticket is single-use: never hand the same page over twice
            break
"""
OPEN = r"""
p = context.new_page()
p.goto(ARG, wait_until="domcontentloaded", timeout=30000)
result = p.url[:120]
"""


def app():
    return instance.machine().get("claude_app") or {}



def signin_url(args):
    url = args[0] if args else None
    return url if url and AUTHORIZE.match(url) else None


def hand_over(link):
    a = app()
    if a.get("wsl"):
        cmd = a.get("command") or "claude-desktop"
        # A second launch passes the link to the running app and exits (with no app running, it starts it and lives
        # as long as the app). In the foreground: WSL kills a session's background leftovers when wsl.exe exits.
        # Not waited for. --exec: no login shell in between (zsh would expand $0/$1 and split the link at &).
        subprocess.Popen(["wsl.exe", "-d", a["wsl"], "--exec", "sh", "-c",
                          'DISPLAY="${DISPLAY:-:0}" exec "$0" "$1" >/dev/null 2>&1', cmd, link],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return f"the Claude app in WSL {a['wsl']} ({cmd})"
    os.startfile(link)
    return "the Windows Claude app"


def main(args):
    if args and args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    name = (instance.machine().get("window_name") or instance.NAME)
    try:
        link = wf.driver(FIND, label="connect", budget=30)
        if not link:
            url = signin_url(args)
            if not url:
                print("no 'One last check' page in this stack's Chrome and no sign-in URL: click Connect on the "
                      "connector in the Claude app first (or pass its oauth/authorize URL)")
                return 1
            host = re.sub(r"^https://([^/]+).*", r"\1", url)
            wf.driver("ARG = " + json.dumps(url) + "\n" + OPEN, label="connect", budget=60)
            print(f"opened the {host} sign-in in the {name} Chrome (automation desktop: Ctrl+Win+Right). Finish it "
                  f"there and stop at 'One last check' without clicking its button. Waiting up to {WAIT // 60} min {WAIT % 60} s...",
                  flush=True)
            t0 = time.time()
            while not link:
                if time.time() - t0 > WAIT:
                    print("timed out: no 'One last check' page appeared; run `aite connect` again when it shows")
                    return 4
                time.sleep(2)
                link = wf.driver(FIND, label="connect", budget=30)
    except wf.Down as e:
        print(f"stack down: {e}")
        return 3
    if not link.startswith("claude://"):
        print("the page's link is not a claude:// link; not handed over")
        return 1
    print("handed the connector sign-in to " + hand_over(link) + "; it shows the connector as connected in a few "
          "seconds")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
