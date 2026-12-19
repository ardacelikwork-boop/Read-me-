"""
Ardora loyalty features (V8 infrastructure, NOT switched on). Owner list 2026-12-17: Ritual Passport, Ardora Collectibles,
Find Your Ritual, Ritual Refill. No birthday gift and no other clubs.

* Ritual Passport: a stamp for each ritual step a customer has bought (cleanse, treat, hydrate, eye, cream);
  completing the passport can unlock an owner-approved reward (none defined yet).
* Ardora Collectibles: numbered 3D-printed series pieces; a customer can hold each piece once; edition sizes are fixed.
* Find Your Ritual: rule-based routine suggestion from skin type + concern + time of day (theme quiz uses the same rules).
* Ritual Refill: reminder date from the product size and the customer's daily use; reminders only for customers who
  gave marketing consent, written to the outbox (no email is sent from here).
All product facts come from the catalog (verified Selfnamed data); usage estimates are configurable assumptions.
"""
import datetime

STEPS = {"S0102": "cleanse", "A5848": "treat", "A5857": "treat", "A5876": "treat", "A5861": "hydrate",
         "A5817": "eye", "S0025": "eye", "S0024": "cream", "S0143": "set", "S0012": "set"}
PASSPORT = ("cleanse", "treat", "hydrate", "eye", "cream")
SET_STEPS = {"S0143": ("treat", "eye", "cream"), "S0012": ("treat", "treat")}  # gift box / duo contents (check catalog before launch)


def passport(purchased_skus):
    stamps = set()
    for sku in purchased_skus:
        step = STEPS.get(sku)
        if step == "set":
            stamps.update(SET_STEPS.get(sku, ()))
        elif step:
            stamps.add(step)
    got = [s for s in PASSPORT if s in stamps]
    return {"stamps": got, "missing": [s for s in PASSPORT if s not in stamps], "complete": len(got) == len(PASSPORT)}


class Collectibles:
    def __init__(self):
        self.series = {}
        self.owned = {}

    def add_series(self, code, name, edition_size):
        self.series[code] = {"name": name, "edition": int(edition_size), "issued": 0}

    def issue(self, code, customer_id):
        s = self.series[code]
        key = (code, str(customer_id))
        if key in self.owned:
            raise ValueError("already_owned")
        if s["issued"] >= s["edition"]:
            raise ValueError("edition_complete")
        s["issued"] += 1
        self.owned[key] = s["issued"]
        return "%s %d/%d" % (s["name"], s["issued"], s["edition"])


# Find Your Ritual: rules use only catalog facts (routine, skin, concerns from ardora-catalog.json).
RULES = {
    "cleanse": ["radiant-glow-facial-wash"],
    "concern": {"dark spots": ["pigment-perfecting-serum", "vitamin-c-serum"], "dullness": ["vitamin-c-serum"],
                "fine lines": ["peptide-anti-aging-serum"], "dehydration": ["double-hydration-boost-gel-ha"],
                "eye area": ["brightening-eye-cream"]},
    "finish": ["peptide-ageless-am-pm-cream"],
}


def find_your_ritual(concern, time_of_day="AM"):
    serums = RULES["concern"].get(concern.lower(), ["double-hydration-boost-gel-ha"])
    routine = RULES["cleanse"] + serums[:2] + RULES["finish"]
    if time_of_day.upper() == "AM":
        return {"steps": routine, "note": "Finish with sunscreen in the morning."}
    return {"steps": routine, "note": None}


# Ritual Refill: ASSUMED daily use in ml (owner/supplier to confirm); size from the catalog.
DAILY_ML = {"serum": 0.5, "cleanser": 2.0, "cream": 1.0, "eye": 0.3, "gel": 0.6}


def refill_date(purchased_on, size_ml, kind, uses_per_day=2, lead_days=7):
    days = int(size_ml / (DAILY_ML[kind] * uses_per_day))
    return purchased_on + datetime.timedelta(days=max(days - lead_days, 7))


def refill_reminder(outbox, customer_id, consent, sku, when):
    if not consent:
        return None
    item = {"action": "refill_reminder_schedule", "customer_id": str(customer_id), "sku": sku, "send_on": when.isoformat(),
            "requires": "approved email app + marketing consent"}
    outbox.append(item)
    return item
