#!/bin/bash
# up.sh THEME PORT [extra args]: restart one emulator and warm its pages
cd "$(dirname "$0")"; T=$1; P=$2; shift 2; pid=$(pgrep -f "emulator.js --theme .* --port $P( |$)"); [ -n "$pid" ] && kill $pid && sleep 0.5
nohup node emulator.js --theme $T --port $P "$@" > /tmp/e$P.log 2>&1 &
for i in $(seq 40); do curl -sk -o /dev/null https://localhost:$P/robots.txt && break; sleep 0.25; done
for u in / /products/vitamin-c-serum /collections/all /cart; do curl -sk -o /dev/null -w "%{http_code} " https://localhost:$P$u; done; echo; cat /tmp/e$P.log | head -20
