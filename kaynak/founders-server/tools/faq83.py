"""V8.3 FAQ update: new 'collection' category (Ritual Collection) + Founders cart progress + production wait.
Regenerates page.faq.json (two sections, each <= 50 blocks: Shopify limit) and faq_items.json (keys q/a kept)."""
import html, importlib, json, sys
sys.path.insert(0, "/home/user/v8content")
p = "/home/user/v8content/faq_data.py"
s = open(p).read()
if '"collection"' not in s:
    s = s.replace('("gift", "Gift Atelier"), ("account", "Account & Security"),',
                  '("gift", "Gift Atelier"), ("collection", "Ritual Collection"), ("account", "Account & Security"),')
    new = '''
 # Ritual Collection (V8.3)
 ("collection","pending","What is the Ardora Ritual Collection?","[Launch approval needed.] A series of modular organizer pieces for your vanity: a base tray and stands for serums, creams, lipsticks, brushes and jewelry that click together. Founders members unlock pieces with their purchases and can find some in the monthly mystery box."),
 ("collection","pending","How do I unlock a collection piece?","[Amounts not final.] Some pieces unlock when your total eligible purchases reach a set amount; others come in the monthly mystery box. Refunds and cancelled orders are deducted from your total."),
 ("collection","ready","Is a collection piece added to my order without asking me?","No. When a piece is ready for you, you choose Add to my collection or No thanks. Nothing is reserved or shipped until you choose Add."),
 ("collection","ready","Can I receive the same collection piece twice?","No. Each piece is added to your collection once, and a mystery box never gives you a piece you already have."),
 ("collection","pending","Can I arrange my pieces online?","[Shown once the collection builder is live.] Yes. On your Founders card page you can place your pieces on a tray, rotate them and save your arrangement."),
 ("collection","pending","Why does my piece say it is being made?","[Owner decision needed: production times.] Collection pieces are 3D printed by Ardora in small batches. If a piece is not in stock when you add it, we make it and reserve it for you as soon as it passes our quality check. It ships with your next eligible order."),
 ("collection","pending","Does the LED mirror module need batteries or charging?","[Owner decision needed: power source, safety certification and care instructions.]"),
 ("founders","ready","How do I know how much more I need to spend to join Founders 100?","While places are available, your cart shows how much more in products you need to add. Tax, shipping and gift cards do not count, and membership is confirmed after payment."),
'''
    s = s.replace('\n]', new + ']', 1) if s.rstrip().endswith(']') else s
    open(p, "w").write(s)
import faq_data
importlib.reload(faq_data)
MEMBERS = {"founders", "rewards", "gift", "collection", "account"}
tp = "/home/user/v8theme/templates/page.faq.json"
t = open(tp).read()
head, body = t[:t.index("{")], t[t.index("{"):]
j = json.loads(body)
for sid, keep in (("faq", lambda c: c not in MEMBERS), ("faq_members", lambda c: c in MEMBERS)):
    blocks, order = {}, []
    for i, (cat, status, q, a) in enumerate(faq_data.FAQ, 1):
        if not keep(cat):
            continue
        k = "q%02d" % i
        blocks[k] = {"type": "question", "settings": {"question": q, "answer": "<p>" + html.escape(a, quote=False) + "</p>", "category": cat, "status": status}}
        order.append(k)
    assert len(blocks) <= 50, (sid, len(blocks))
    j["sections"][sid]["blocks"], j["sections"][sid]["block_order"] = blocks, order
open(tp, "w").write(head + json.dumps(j, indent=2, ensure_ascii=False) + "\n")
json.dump([dict(zip(("category", "status", "q", "a"), x)) for x in faq_data.FAQ], open("/home/user/v8content/faq_items.json", "w"), indent=1, ensure_ascii=False)
print(len(faq_data.FAQ), "questions;", sum(1 for x in faq_data.FAQ if x[1] == "ready"), "ready;",
      {sid: len(j["sections"][sid]["blocks"]) for sid in ("faq", "faq_members")})
