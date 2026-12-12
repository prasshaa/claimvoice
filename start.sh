#!/usr/bin/env bash
# ClaimVoice one-command start (macOS / Linux).
#   ./start.sh              set up (first run ~1 min), start, open the browser
#   ./start.sh --reset      wipe local data first (fresh demo ward)
#   ./start.sh --no-ai      rules only, never calls the AI
#   ./start.sh --no-browser don't open a browser (e.g. over SSH)
#   PORT=3005 ./start.sh    another port (default 3000, next free one if busy)
# AI assist turns on by itself when a key file exists: .secrets/gemini_free.key (or .secrets/gemini.key),
# or GEMINI_API_KEY is set. The key is never printed. Without one, the app runs the offline rules path.
set -euo pipefail
cd "$(dirname "$0")"
RESET=0; NOAI=0; BROWSER=1
for a in "$@"; do case "$a" in
  --reset) RESET=1;; --no-ai) NOAI=1;; --no-browser) BROWSER=0;;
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

# 3. data + demo seed (the server seeds the demo ward on first start)
export DATA_DIR="${DATA_DIR:-$PWD/data}"
if [ "$RESET" = 1 ]; then say "Fresh demo: clearing $DATA_DIR"; rm -rf "$DATA_DIR"; fi
mkdir -p "$DATA_DIR"

# 4. AI assist (rules always run first; AI only helps, with a fast timeout and the rules fallback)
unset CV_AI_OFF || true
if [ "$NOAI" = 1 ]; then export CV_AI_OFF=1; say "AI assist: off (--no-ai). Rules only."
elif [ -s .secrets/gemini_free.key ] || [ -s .secrets/gemini.key ]; then
  KF=.secrets/gemini_free.key; [ -s "$KF" ] || KF=.secrets/gemini.key
  export CV_LLM_PROVIDER=gemini CV_GEMINI_KEY_FILE="$PWD/$KF"
  export CV_AI_MIN_INTERVAL="${CV_AI_MIN_INTERVAL:-4.5}" CV_AI_TIMEOUT="${CV_AI_TIMEOUT:-6}"
  say "AI assist: on (key file $KF found; key not shown). Falls back to rules in 6 s if the AI is slow."
elif [ -n "${GEMINI_API_KEY:-}" ]; then
  export CV_LLM_PROVIDER=gemini CV_AI_MIN_INTERVAL="${CV_AI_MIN_INTERVAL:-4.5}"
  say "AI assist: on (GEMINI_API_KEY set; key not shown)."
else say "AI assist: off (no key in .secrets/). Rules only; everything still works."; fi

# 5. a free port
PORT="${PORT:-3000}"
port_busy() { "$PY" -c 'import socket,sys; s=socket.socket(); s.settimeout(0.3); sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1]))) == 0 else 1)' "$1"; }
for _ in $(seq 1 10); do port_busy "$PORT" || break; say "Port $PORT is busy, trying $((PORT + 1))"; PORT=$((PORT + 1)); done
URL="http://localhost:$PORT"

# 6. open the browser once the server answers
if [ "$BROWSER" = 1 ]; then
  ( for _ in $(seq 1 60); do
      if "$PY" -c 'import urllib.request,sys; urllib.request.urlopen(sys.argv[1] + "/healthz", timeout=1)' "$URL" 2>/dev/null; then
        if command -v open >/dev/null 2>&1; then open "$URL"; elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$URL" >/dev/null 2>&1; fi; exit 0; fi
      sleep 0.5; done ) &
fi
say "ClaimVoice → $URL   (logins: dr.rao / sister.lakshmi / swathi / admin · password demo123 · PIN 1234)   Ctrl+C to stop"
exec .venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT"
