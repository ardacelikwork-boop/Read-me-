#!/usr/bin/env bash
# Ardora test runner (V9.1). Used both locally and by the draft GitHub Actions workflow.
# usage: run-tests.sh <server_dir> <results_dir>      optional: V89= / V90=<older server folder> add the rollback drills
# Runs every suite even if one fails, keeps raw outputs and exit codes, writes OZET.md + ozet.json, exits 1 if anything failed.
set -u
SRV="$(cd "$1" && pwd)"; OUT="$(mkdir -p "$2" && cd "$2" && pwd)"
declare -A PID RC
start() { # name, command... (in the background, own log)
  local name="$1"; shift
  ( cd "$SRV" && "$@" ) > "$OUT/$name.txt" 2>&1 & PID[$name]=$!
}
finish() { local k; for k in "$@"; do wait "${PID[$k]}"; RC[$k]=$?; echo "$k: exit ${RC[$k]}"; done; }

PROD=$(cd "$SRV" && ls *.py | grep -v -E '^(test_|repro)' | tr '\n' ' ')
( cd "$SRV" && python3 build_panel.py ) || exit 1
start unittest python3 -m unittest discover -p 'test_*.py' -v
start localinv-python-js node tests_js/localinv.test.js
start node-profit node tests_js/profit.test.js
start node-analytics node tests_js/analytics.test.js
start bandit-prod python3 -m bandit $PROD
start bandit-tools python3 -m bandit -r tools
start optik-bulgulari python3 tools/repro_v90.py .
finish localinv-python-js node-profit node-analytics bandit-prod bandit-tools optik-bulgulari unittest
# timing-sensitive suites run on their own
start panel-playwright-axe env VERBOSE=1 node tests_js/panel.test.js
finish panel-playwright-axe
start geri-yukleme-provasi python3 tools/restore_drill.py ${V89:+--v89 "$V89"} ${V90:+--v90 "$V90"}
start felaket-senaryolari python3 tools/dr_scenarios.py
finish geri-yukleme-provasi felaket-senaryolari
start yonlendirme-simulasyonu python3 tools/routing_sim.py --out "$OUT/yonlendirme-simulasyonu.json"
finish yonlendirme-simulasyonu

python3 - "$OUT" "${GITHUB_SHA:-local}" $(for k in "${!RC[@]}"; do echo "$k=${RC[$k]}"; done) <<'PY'
import json, re, sys, time
out, sha = sys.argv[1:3]
rc = dict((k, int(v)) for k, v in (a.split("=") for a in sys.argv[3:]))
text = {k: open(f"{out}/{k}.txt", encoding="utf-8", errors="replace").read() for k in rc}
def last(k, rx):
    m = re.findall(rx, text[k]); return m[-1] if m else "sonuç satırı yok"
def bandit(k):
    m = re.search(r"by severity\):.*?Low: (\d+)\s+Medium: (\d+)\s+High: (\d+)", text[k], re.S)
    return "Düşük %s, Orta %s, Yüksek %s" % m.groups() if m else "sonuç satırı yok"
rows = [("unittest", "Python unittest (tümü)", last("unittest", r"Ran \d+ tests") + ", " + (text["unittest"].strip().splitlines() or [""])[-1]),
        ("localinv-python-js", "Local Inventory Python = JS", last("localinv-python-js", r"\d+ passed, \d+ failed")),
        ("node-profit", "profit.js vektörleri", last("node-profit", r"\d+ passed, \d+ failed")),
        ("node-analytics", "Analytics mock", last("node-analytics", r"\d+ passed, \d+ failed")),
        ("panel-playwright-axe", "Panel (Playwright + axe, tüm seviyeler)", last("panel-playwright-axe", r"\d+ passed, \d+ failed")),
        ("optik-bulgulari", "Optik F01-F08 tekrar betiği", last("optik-bulgulari", r"\d+ of \d+ checks reproduce")),
        ("geri-yukleme-provasi", "Yedekten dönme provası", last("geri-yukleme-provasi", r"\d+ steps failed")),
        ("felaket-senaryolari", "Felaket senaryoları", last("felaket-senaryolari", r"\d+ steps failed")),
        ("yonlendirme-simulasyonu", "Selfnamed yönlendirme ve karma satış günü", last("yonlendirme-simulasyonu", r"\d+ scenarios, \d+ scenarios failed")),
        ("bandit-prod", "Bandit, üretim modülleri", bandit("bandit-prod")),
        ("bandit-tools", "Bandit, geliştirici araçları (bilgi amaçlı)", bandit("bandit-tools"))]
bad = [k for k, _, _ in rows if rc[k] and k != "bandit-tools"]
now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
with open(f"{out}/OZET.md", "w", encoding="utf-8") as f:
    f.write(f"# Test özeti\n\nTarih (UTC): {now} · Commit: {sha}\n\n| Test | Sonuç | Çıkış kodu | Ham çıktı |\n|---|---|---|---|\n")
    f.writelines(f"| {n} | {s} | {rc[k]} | [{k}.txt]({k}.txt) |\n" for k, n, s in rows)
    f.write("\nGenel sonuç: " + ("BAŞARISIZ: " + ", ".join(bad) if bad else "GEÇTİ") + "\n")
with open(f"{out}/ozet.json", "w", encoding="utf-8") as f:
    json.dump({"utc": now, "commit": sha, "passed": not bad, "results": [{"suite": k, "exit": rc[k], "result": s} for k, _, s in rows]}, f, ensure_ascii=False, indent=1)
print("\n".join(f"{k}: {s}" for k, _, s in rows)); sys.exit(1 if bad else 0)
PY
