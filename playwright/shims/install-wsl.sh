#!/bin/sh
# Install the WSL shims (corp stack): /usr/local/bin/aite, and aite-browser with its .desktop entry. Run as root from
# this folder:
#   wsl -u root -- sh install-wsl.sh
# then, as yourself, make aite-browser the default browser (README.md here, "aite-browser"):
#   wsl -- xdg-settings set default-web-browser aite-browser.desktop
set -e
here=$(dirname "$0")
tr -d '\r' < "$here/aite-wsl" > /usr/local/bin/aite
tr -d '\r' < "$here/aite-browser" > /usr/local/bin/aite-browser
tr -d '\r' < "$here/aite-browser.desktop" > /usr/share/applications/aite-browser.desktop
chmod 755 /usr/local/bin/aite /usr/local/bin/aite-browser
chmod 644 /usr/share/applications/aite-browser.desktop
echo "installed /usr/local/bin/aite, /usr/local/bin/aite-browser, /usr/share/applications/aite-browser.desktop"
