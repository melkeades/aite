# aite shims

The `aite` command on PATH, one per shell. Each one only gets the arguments to Windows Python running `../aite.py`
intact; `aite.py` does the rest (README "aite").

| File | Install to | Stack |
|---|---|---|
| `aite.cmd` | `C:\bin\path\aite.cmd` (PowerShell, cmd) | default |
| `aite-gitbash` | `C:\bin\path\aite` (Git Bash finds it before `aite.cmd`) | default |
| `aite-wsl` | WSL `/usr/local/bin/aite` (bash, zsh) | corp |
| `aite-browser`, `aite-browser.desktop` | WSL `/usr/local/bin/aite-browser`, `/usr/share/applications/` | corp |

## Install or update

```powershell
.\install.ps1                                   # Windows: both Windows shims into C:\bin\path
wsl -u root -- sh install-wsl.sh                # WSL: from this folder; strips Windows line endings
wsl -- xdg-settings set default-web-browser aite-browser.desktop   # WSL, as yourself: once
```

`C:\bin\path` must be on the user's PATH. The shims name this repo (`C:\Users\Serj\GitHub\aite`) and `C:\Python312`
by absolute path: change them in the three files if either moves, then install again. A second WSL stack is a copy of
`aite-wsl` with another `AITE_INSTANCE` and command name.

## Why each shim converts what it converts

- **Git Bash** rewrites every argument that starts with `/` into a Windows path before a Windows program sees it, so
  the Webflow page path `/pricing` would reach Python as `C:/Program Files/Git/pricing`. The shim turns that off
  (`MSYS_NO_PATHCONV`) and converts only real Git Bash paths (`/c/...`, `/tmp/...`, `$HOME/...`, also as the value
  of `KEY=` or `--opt=`) with `cygpath -w`.
- **WSL**: Windows Python can't open `/home/serj/x.py`. The shim converts words under `/home`, `/tmp`, `/mnt`,
  `/root`, `/srv`, `/opt`, words starting `./` or `../`, and relative paths with a `/` that exist, with `wslpath -w`
  (also as the value of `KEY=` or `--opt=`). Every other absolute word is a page path (`/`, `/pricing`,
  `/blog/post`) and passes untouched. `AITE_INSTANCE` reaches Windows through `WSLENV`. The stack's ports are reached
  on localhost, so WSL needs mirrored networking (`networkingMode=mirrored` in `.wslconfig`).
- **PowerShell / cmd** need nothing: `aite.cmd` passes `%*`.
- **aite-browser** is WSL's default browser so that a Claude connector sign-in opened by the corp Claude app runs
  `aite connect URL` (README "Connector sign-ins") instead of opening in Linux Chrome. Only URLs that match
  `connect.py`'s `AUTHORIZE` pattern (an `/authorize` path with `redirect_uri` back to claude.ai's MCP callback as a
  real query parameter) are taken; keep the two patterns the same. Everything else goes to `google-chrome-stable`.

## Check after a change

Run each of these in PowerShell, Git Bash, WSL bash and WSL zsh, from a folder outside the repo that holds a
read-only snippet `snip.py`:

```
aite status                              # "stack: default" on Windows, "stack: corp" in WSL
aite x snip.py                           # relative path
aite x <absolute path to snip.py>        # absolute path in that shell's own form
aite py SOME_DIR=<absolute dir> <script that prints sys.argv and os.environ["SOME_DIR"]> / /pricing "a b"
                                         # argv stays ["/", "/pricing", "a b"]; SOME_DIR is a Windows path that exists
aite live --fresh --shots <absolute dir> --widths 390 https://example.com/      # the image lands in that dir
aite nope                                # usage, exit 1
```

After changing `aite-browser` (WSL), with stubs for `aite` and Chrome first in PATH: a Webflow sign-in URL calls
`aite connect URL`; `https://example.com/page`, a URL that only contains the redirect text, one with `/authorize`
inside its query, and one whose redirect value runs on (`...auth_callbackx.evil`) all go to Chrome.
