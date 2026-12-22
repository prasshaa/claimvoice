#!/usr/bin/env bash
# ClaimVoice one-command start (macOS / Linux).
#   ./start.sh              set up (first run ~1 min), start, open the browser
#   ./start.sh --phone      also open a temporary HTTPS link so your phone's mic works
#   ./start.sh --reset      wipe local data first (fresh demo)
#   ./start.sh --no-ai      disable Voice AI (rules only)
#   ./start.sh --no-browser don't open a browser (e.g. over SSH)
#   PORT=3005 ./start.sh    another port (default 3000, next free one if busy)
# Voice AI turns on automatically when .secrets/gemini_free.key (or .secrets/gemini.key)
# exists, or GEMINI_API_KEY is set. The key is never printed.
set -euo pipefail
cd "$(dirname "$0")"
RESET=0; NOAI=0; BROWSER=1; PHONE=0
for a in "$@"; do case "$a" in
  --reset) RESET=1;; --no-ai) NOAI=1;; --no-browser) BROWSER=0;; --phone) PHONE=1;;
  -h|--help) sed -n '2,10p' "$0"; exit 0;;
  *) echo "Unknown option $a (try --help)"; exit 2;; esac; done

say() { printf '\033[1;36m▸ %s\033[0m\n' "$*"; }
die() { printf '\033[1;31m✗ %s\033[0m\n' "$*"; exit 1; }

# 1. Python 3.10+
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' 2>/dev/null; then PY="$c"; break; fi
done
[ -n "$PY" ] || die "Python 3.10 or newer is needed. On a Mac: brew install python@3.12  (or download from python.org), then run ./start.sh again."
say "Using $($PY --version)"

# 2. venv + packages (re-installs only when requirements.txt changes)
if [ ! -x .venv/bin/python ]; then say "Creating .venv"; "$PY" -m venv .venv || die "Couldn't create the venv (on Debian/Ubuntu: sudo apt install python3-venv)."; fi
STAMP=.venv/.cv_requirements
if [ ! -f "$STAMP" ] || ! cmp -s requirements.txt "$STAMP"; then
  say "Installing packages (first run takes about a minute)"
  .venv/bin/python -m pip install -q --upgrade pip >/dev/null 2>&1 || true
  .venv/bin/python -m pip install -q -r requirements.txt || die "pip install failed. Check the internet connection and run ./start.sh again."
  cp requirements.txt "$STAMP"
fi

# 3. data + demo seed
export DATA_DIR="${DATA_DIR:-$PWD/data}"
if [ "$RESET" = 1 ]; then say "Fresh demo: clearing $DATA_DIR"; rm -rf "$DATA_DIR"; fi
mkdir -p "$DATA_DIR"

# 4. Voice AI (free Gemini key)
unset CV_AI_OFF || true
if [ "$NOAI" = 1 ]; then export CV_AI_OFF=1; say "Voice AI: off (--no-ai)."
elif [ -s .secrets/gemini_free.key ] || [ -s .secrets/gemini.key ]; then
  KF=.secrets/gemini_free.key; [ -s "$KF" ] || KF=.secrets/gemini.key
  export CV_LLM_PROVIDER=gemini CV_GEMINI_KEY_FILE="$PWD/$KF"
  say "Voice AI: on (key file $KF found; key not shown)."
elif [ -n "${GEMINI_API_KEY:-}" ]; then
  export CV_LLM_PROVIDER=gemini
  say "Voice AI: on (GEMINI_API_KEY set; key not shown)."
else say "Voice AI: off (no key found in .secrets/gemini_free.key). Add your free Gemini key to enable live voice."; fi

# 5. a free port
PORT="${PORT:-3000}"
port_busy() { "$PY" -c 'import socket,sys; s=socket.socket(); s.settimeout(0.3); sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)' "$1"; }
for _ in $(seq 1 10); do port_busy "$PORT" || break; say "Port $PORT is busy, trying $((PORT + 1))"; PORT=$((PORT + 1)); done
URL="http://localhost:$PORT"

# 6. Optional temporary HTTPS link for testing on iPhone / Android (--phone)
TUNNEL_PID=""
cleanup() { [ -n "$TUNNEL_PID" ] && kill "$TUNNEL_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

if [ "$PHONE" = 1 ]; then
  if command -v cloudflared >/dev/null 2>&1; then
    say "Starting temporary HTTPS tunnel for phone mic access (closes when you press Ctrl+C)..."
    cloudflared tunnel --url "$URL" 2>&1 | grep --line-buffered -oE 'https://[a-z0-9-]+\.trycloudflare\.com' | while read -r PUB; do
      say "Open this link on your phone: $PUB"
    done &
    TUNNEL_PID=$!
  else
    say "To open on your phone with mic access (HTTPS), install cloudflared once:  brew install cloudflared"
    say "Then run:  ./start.sh --phone"
  fi
fi

# 7. open the browser once the server answers
if [ "$BROWSER" = 1 ]; then
  ( for _ in $(seq 1 60); do
      if "$PY" -c 'import urllib.request,sys; urllib.request.urlopen(sys.argv[1] + "/healthz", timeout=1)' "$URL" 2>/dev/null; then
        if command -v open >/dev/null 2>&1; then open "$URL"; elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL" >/dev/null 2>&1; fi; exit 0; fi
      sleep 0.5; done ) &
fi
say "ClaimVoice Voice AI → $URL   (Ctrl+C to stop)"
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
