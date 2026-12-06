#!/bin/sh
# Install the WSL aite shim (corp stack) as /usr/local/bin/aite. Run as root from this folder:
#   wsl -u root -- sh install-wsl.sh
set -e
here=$(dirname "$0")
tr -d '\r' < "$here/aite-wsl" > /usr/local/bin/aite
chmod 755 /usr/local/bin/aite
echo "installed /usr/local/bin/aite"
