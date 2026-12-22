#!/bin/zsh
# Set this Mac up as the pixelbricks server. Safe to run again (it keeps your settings, token and key).
#
#   ./install.sh                 install and start the server, then open its setup page
#   ./install.sh --port 8100     use another port (default 8099)
#   ./install.sh --no-open       don't open the browser at the end
#   ./install.sh --no-service    set everything up but don't install or start the login item (tests, CI); then run
#                                python3 server/viewer.py --port 8099 yourself
#
# What it does: checks for Apple's command line tools (Python, git, a C++ compiler), makes sure Python has Pillow (in
# .venv if the system Python lacks it), creates ~/.config/pixelbricks/ with an API token and a firmware signing key, builds
# the panel simulator (the preview and the setup page's QR codes use it), installs a login item (launchd) that keeps the
# server running, and opens the setup page. Building firmware needs PlatformIO too; it says how if it is missing.
set -euo pipefail
ROOT=${0:A:h}
PORT=8099
LABEL=local.pixelbricks.server
OPEN=1
SERVICE=1
while (( $# )); do
  case $1 in
    --port) PORT=$2; shift ;;
    --label) LABEL=$2; shift ;;        # the launchd job's name (to run a second copy beside another)
    --no-open) OPEN=0 ;;
    --no-service) SERVICE=0; OPEN=0 ;;
    *) print -u2 "unknown option $1 (see the top of install.sh)"; exit 2 ;;
  esac
  shift
done
CONF=$HOME/.config/pixelbricks
# settings from before the project was renamed: move them, and leave a link at the old path
OLD_CONF=$HOME/.config/led-wall
if [[ -d $OLD_CONF && ! -L $OLD_CONF && ! -e $CONF ]]; then mv $OLD_CONF $CONF && ln -s $CONF $OLD_CONF; fi
AGENT=$HOME/Library/LaunchAgents/$LABEL.plist
[[ $LABEL == local.pixelbricks.server ]] && LOG=$ROOT/logs/server || LOG=$ROOT/logs/$LABEL
step() { print -P "%F{214}==>%f $*"; }
die() { print -u2 -P "%F{red}$*%f"; exit 1; }

[[ $(uname) == Darwin ]] || die "This installer is for macOS."

step "Command line tools"
if ! xcode-select -p >/dev/null 2>&1; then
  xcode-select --install 2>/dev/null || true
  die "Install Apple's command line tools in the window that opened, then run ./install.sh again."
fi

step "Python"
# Apple's own (/usr/bin/python3) is 3.8 with older command line tools, so look for a newer one too: python.org, Homebrew.
PYTHONS=(/usr/bin/python3 /Library/Frameworks/Python.framework/Versions/Current/bin/python3
         /opt/homebrew/bin/python3 /usr/local/bin/python3 ${commands[python3]-})
PY=
for c in $PYTHONS; do
  if $c -c 'import sys, venv; assert sys.version_info >= (3, 9)' 2>/dev/null; then PY=$c; break; fi
done
if [[ -z $PY ]]; then
  print -u2 "   Apple's Python here: $(/usr/bin/python3 --version 2>&1 | head -1)"
  die "Python 3.9 or newer is needed. Install it from https://www.python.org/downloads/macos/ then run this again."
fi
# python.org's Python can't check web addresses until its certificates are installed: the weather would never load.
if ! $PY -c 'import ssl, sys; sys.exit(not ssl.create_default_context().cert_store_stats()["x509_ca"])' 2>/dev/null; then
  die "$PY has no web certificates. In Applications, open the Python folder, double-click 'Install Certificates.command', then run this again."
fi
if ! $PY -c 'import PIL' 2>/dev/null; then
  [[ -x $ROOT/.venv/bin/python3 ]] || $PY -m venv $ROOT/.venv
  $ROOT/.venv/bin/python3 -m pip install --quiet --upgrade pip
  $ROOT/.venv/bin/python3 -m pip install --quiet -r $ROOT/server/requirements.txt
  PY=$ROOT/.venv/bin/python3
fi
print "   using $PY"

step "Settings in $CONF"
mkdir -p $CONF && chmod 700 $CONF
[[ -f $CONF/config.json ]] || print '{}' > $CONF/config.json
if [[ ! -f $CONF/api_token ]]; then
  (umask 077; $PY -c 'import secrets; print(secrets.token_urlsafe(32))' > $CONF/api_token)
fi
if [[ ! -f $CONF/ota_key.pem ]]; then
  (umask 077; openssl ecparam -name prime256v1 -genkey -noout -out $CONF/ota_key.pem)
fi
chmod 600 $CONF/api_token $CONF/ota_key.pem

step "Panel simulator"
$ROOT/sim/build.sh system:find $ROOT/sim/out/_build.png >/dev/null

step "Firmware tools"
source $ROOT/server/scripts/find_pio.sh
if [[ -n $PIO ]]; then
  print "   PlatformIO is installed ($PIO)"
elif command -v uv >/dev/null; then
  uv tool install --upgrade --python 3.13 platformio
else
  [[ -z $PIO_OLD ]] || print "   $PIO_OLD: the firmware needs PlatformIO 6.2.0 or newer."
  print "   Not installed (only needed to build firmware): brew install uv && uv tool install --python 3.13 platformio"
fi

if (( ! SERVICE )); then
  step "Done (no login item). Start the server with: $PY $ROOT/server/viewer.py --port $PORT"
  exit 0
fi

step "Server (launchd job $LABEL, port $PORT)"
mkdir -p $ROOT/logs ${AGENT:h}
if lsof -nP -iTCP:$PORT -sTCP:LISTEN >/dev/null 2>&1 && ! launchctl print gui/$UID/$LABEL >/dev/null 2>&1; then
  die "Port $PORT is in use by something else (another pixelbricks server?). Choose another with --port."
fi
sed -e "s|@LABEL@|$LABEL|g" -e "s|@PYTHON@|$PY|g" -e "s|@ROOT@|$ROOT|g" -e "s|@PORT@|$PORT|g" -e "s|@HOME@|$HOME|g" -e "s|@LOG@|$LOG|g" \
  $ROOT/launchd/server.plist.in > $AGENT
launchctl bootout gui/$UID/$LABEL 2>/dev/null || true
launchctl bootstrap gui/$UID $AGENT
for i in {1..40}; do
  curl -sf -o /dev/null http://127.0.0.1:$PORT/api/apps && break
  sleep 0.5
done
curl -sf -o /dev/null http://127.0.0.1:$PORT/api/apps || die "The server did not start: see $LOG.err.log"

step "Done. The server runs now and at every login."
print "   Setup page: http://localhost:$PORT/#setup (it asks for the API token in $CONF/api_token;"
print "   the page this opens is already signed in)"
print "   If macOS asks whether Python may accept incoming network connections, choose Allow: the panel and your"
print "   phone connect to it."
(( OPEN )) && open "http://localhost:$PORT/#setup&token=$(cat $CONF/api_token)"
exit 0
