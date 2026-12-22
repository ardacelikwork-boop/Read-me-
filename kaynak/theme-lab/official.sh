#!/bin/bash
# Official before/after run: strictly one Lighthouse at a time, V9.0 and V9.1 alternating page by page.
cd "$(dirname "$0")"; O=${OUT:-/tmp/lh}
for p in home product collection cart; do for x in "v90 9186" "v91 9191"; do set -- $x; THROTTLE=devtools node lh.js $1 $2 3 $O/applied $p; done; done
for p in home product collection cart; do for x in "v90 9186" "v91 9191"; do set -- $x; THROTTLE=simulate node lh.js $1 $2 1 $O/simulated $p; done; done
THROTTLE=simulate node lh.js v91-indexable 9192 1 $O/indexable
echo DONE
