#!/usr/bin/env bash
# Ardora test runner (V8.8). Used both locally and by the draft GitHub Actions workflow.
# usage: run-tests.sh <server_dir> <results_dir>
# Runs every suite even if one fails, writes raw outputs + OZET.md + ozet.json, then exits 1 if anything failed.
# Failures are never hidden: each suite's exit code and raw log are kept.
set -u
SRV="$(cd "$1" && pwd)"; OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
declare -A RC
run() { # name, command...
  local name="$1"; shift
  ( cd "$SRV" && "$@" ) > "$OUT/$name.txt" 2>&1; RC[$name]=$?
  echo "$name: exit ${RC[$name]}"
}
run unittest python3 -m unittest discover -p 'test_*.py' -v
run node-profit node tests_js/profit.test.js
run node-analytics node tests_js/analytics.test.js
run panel-playwright-axe node tests_js/panel.test.js
# Bandit: production modules (top-level *.py except tests/repro) and dev tools reported separately.
PROD=$(cd "$SRV" && ls *.py | grep -v -E '^(test_|repro)' | tr '\n' ' ')
run bandit-prod bandit $PROD
run bandit-tools bandit -r tools
py=$(grep -E '^Ran [0-9]+ tests' "$OUT/unittest.txt" | awk '{print $2}')
pyok=$(tail -3 "$OUT/unittest.txt" | grep -c '^OK')
prof=$(grep -o 'vectors: [0-9]* passed, [0-9]* failed' "$OUT/node-profit.txt")
ana=$(grep -o 'mock: [0-9]* passed, [0-9]* failed' "$OUT/node-analytics.txt")
pan=$(grep -o 'panel tests: [0-9]* passed, [0-9]* failed' "$OUT/panel-playwright-axe.txt")
bp=$(grep -E 'Low:|Medium:|High:' "$OUT/bandit-prod.txt" | head -3 | awk '{print $2}' | tr '\n' '/')
bt=$(grep -E 'Low:|Medium:|High:' "$OUT/bandit-tools.txt" | head -3 | awk '{print $2}' | tr '\n' '/')
FAIL=0; for k in unittest node-profit node-analytics panel-playwright-axe; do [ "${RC[$k]}" = 0 ] || FAIL=1; done
grep -q 'High: [1-9]\|Medium: [1-9]' "$OUT/bandit-prod.txt" && FAIL=1
{
 echo "# Test özeti"; echo; echo "Tarih (UTC): $(date -u +%FT%TZ) · Commit: ${GITHUB_SHA:-yerel}"; echo
 echo "| Test | Sonuç | Çıkış kodu | Ham çıktı |"; echo "|---|---|---|---|"
 echo "| Python unittest | $py test, OK=$pyok | ${RC[unittest]} | [unittest.txt](unittest.txt) |"
 echo "| profit.js vektörleri | $prof | ${RC[node-profit]} | [node-profit.txt](node-profit.txt) |"
 echo "| analytics mock | $ana | ${RC[node-analytics]} | [node-analytics.txt](node-analytics.txt) |"
 echo "| Panel (Playwright + axe) | $pan | ${RC[panel-playwright-axe]} | [panel-playwright-axe.txt](panel-playwright-axe.txt) |"
 echo "| Bandit üretim modülleri (Düşük/Orta/Yüksek) | ${bp%/} | ${RC[bandit-prod]} | [bandit-prod.txt](bandit-prod.txt) |"
 echo "| Bandit tools/ (geliştirici betikleri) | ${bt%/} | ${RC[bandit-tools]} | [bandit-tools.txt](bandit-tools.txt) |"
 echo; echo "Genel sonuç: $([ $FAIL = 0 ] && echo GEÇTİ || echo BAŞARISIZ)"
} > "$OUT/OZET.md"
python3 - "$OUT" "$FAIL" <<PY
import json,sys
out,fail=sys.argv[1],sys.argv[2]
json.dump({"python_tests":"$py","python_ok":"$pyok"=="1","profit_js":"$prof","analytics":"$ana","panel":"$pan",
 "bandit_prod_low_med_high":"${bp%/}","bandit_tools_low_med_high":"${bt%/}",
 "exit_codes":{"unittest":${RC[unittest]},"node_profit":${RC[node-profit]},"node_analytics":${RC[node-analytics]},"panel":${RC[panel-playwright-axe]},"bandit_prod":${RC[bandit-prod]},"bandit_tools":${RC[bandit-tools]}},
 "overall":"FAIL" if fail=="1" else "PASS"},open(out+"/ozet.json","w"),ensure_ascii=False,indent=1)
PY
cat "$OUT/OZET.md"
exit $FAIL
