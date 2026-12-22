"""Build the single-file owner panel: python3 build_panel.py [out.html]
Inlines web/profit.js, web/analytics_mock.js, web/localinv.js (V8.9) and the data files (launch, media, seo, synthetic members)."""
import json
import os
import sys

import memberops

HERE = os.path.dirname(os.path.abspath(__file__))


def build(out):
    src = open(os.path.join(HERE, "web", "panel_src.html"), encoding="utf-8").read()

    def js(name):
        return open(os.path.join(HERE, "web", name), encoding="utf-8").read().replace("</script", "<\\/script")

    def data(obj):
        return json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    src = src.replace("<script id=\"profit-js\">/* profit.js inlined by build */</script>", "<script id=\"profit-js\">" + js("profit.js") + "</script>")
    src = src.replace("<script id=\"analytics-js\">/* analytics_mock.js inlined by build */</script>", "<script id=\"analytics-js\">" + js("analytics_mock.js") + "</script>")
    src = src.replace("<script id=\"localinv-js\">/* localinv.js inlined by build */</script>", "<script id=\"localinv-js\">" + js("localinv.js") + "</script>")
    for name in ("launch", "media", "seo"):
        with open(os.path.join(HERE, "web", "data", name + ".json"), encoding="utf-8") as f:
            src = src.replace(f'<script id="data-{name}" type="application/json">{{}}</script>',
                              f'<script id="data-{name}" type="application/json">{data(json.load(f))}</script>')
    src = src.replace('<script id="data-members" type="application/json">{}</script>',
                      '<script id="data-members" type="application/json">' + data(memberops.build()) + "</script>")
    if "inlined by build" in src or '"application/json">{}<' in src:
        raise RuntimeError("panel build left a placeholder")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        f.write(src)
    return len(src)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, "dist", "ardora-v9.0-owner-panel.html")
    print(out, build(out), "bytes")
