"""V9.1 commercial rules the owner approved on 2026-12-22, in one place, and what is still waiting for a decision.

Nothing here switches anything on. Point redemption, Monthly Drops and gift promotions stay OFF until the open points in
PENDING are decided; test_v91.py fails if an approved number in another module drifts away from this file.
"""
APPROVED = {
    "founders_min_net_usd": 100,        # product total after discounts; no tax, delivery or gift cards
    "founders_cap": 100,                # online and local together, one per customer and verified phone
    "founders_qr": False,
    "activation_digits": 16,            # random, single use
    "points_per_net_usd": 1,
    "points_hold_days": 30,
    "points_block": (100, 200),         # 100 points = 200 cents
    "free_shipping_min_cents": 7500,    # standard online orders
    "local_same_rights": True,          # K7
    "local_stock_budget_usd": 500,
}
PENDING = {
    "points_redemption": "How points are spent (code or product, smallest amount, on which orders, expiry). Redemption stays off.",
    "free_shipping_details": "Whether $75 counts before or after discounts (draft here: after), which states, and returns below $75.",
    "monthly_drops": "Gift list, budget per month and spend levels. The program stays off.",
    "founders_discount": "The lasting Founders benefit after the first order.",
    "local_claim_window": "How long a local sale can be linked to an account (draft: 30 days).",
}


def points_value_cents(points):
    """Money value of a point balance, rounded down to whole cents. Used for the liability figure, not to pay anything out."""
    n, cents = APPROVED["points_block"]
    return max(points, 0) * cents // n


def free_standard_shipping(order_lines_net_cents, channel="online", method="standard"):
    """True when Ardora pays standard shipping. Local courier delivery is always priced on its own."""
    return channel == "online" and method == "standard" and order_lines_net_cents >= APPROVED["free_shipping_min_cents"]
