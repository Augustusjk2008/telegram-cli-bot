"""Label Office: turn a table into a list by many rules that touch each other."""

from __future__ import annotations

from .item import HARD, Item, chosen, each, ending, rng, value

CUSTOMERS = ("Adler", "Brandt", "Costa", "Dumont", "Eriksen", "Fuchs")
COUNTRIES = ("DE", "FR", "IT", "PL")


def variant(r) -> dict:
    return {
        "number": r.choice(("smallest", "largest")), "least": r.choice((30, 40, 50)), "banned": r.choice(COUNTRIES),
        "over": r.choice((150, 180, 200)), "days": r.choice(("earliest", "latest")), "within": r.choice(("larger", "smaller")),
        "every": r.choice((3, 4)),
    }


def parcels(orders, rules) -> list[dict]:
    groups: dict[tuple, list] = {}
    for order in orders:
        groups.setdefault((order["customer"], order["day"]), []).append(order)
    pick = min if rules["number"] == "smallest" else max
    return [{
        "number": pick(o["number"] for o in group), "count": len(group), "customer": group[0]["customer"], "day": group[0]["day"],
        "country": group[0]["country"], "total": sum(o["total"] for o in group),
        "paid": all(o["paid"] for o in group), "express": any(o["express"] for o in group),
    } for group in groups.values()]


def kept(parcel, rules) -> bool:
    if parcel["country"] == rules["banned"]:
        return parcel["paid"] and parcel["total"] > rules["over"]
    return parcel["express"] or parcel["paid"] and parcel["total"] >= rules["least"]


def arrange(items, rules) -> list[dict]:
    days, totals = (1 if rules["days"] == "earliest" else -1), (-1 if rules["within"] == "larger" else 1)
    return sorted(items, key=lambda p: (0, p["number"]) if p["express"] else (1, days * p["day"], totals * p["total"]))


def labels(items, rules) -> list[str]:
    result = []
    for i, p in enumerate(items):
        text = f"{p['customer'][:2]}-{p['number']}" + (f"+{p['count']}" if p["count"] > 1 else "")
        if (i + 1) % rules["every"] == 0:
            text += "-X"
        if not i or items[i - 1]["country"] != p["country"]:
            text += f"-{p['country']}"
        result.append(text)
    return result


def _orders(r, count):
    home = {name: r.choice(COUNTRIES) for name in CUSTOMERS}
    numbers = r.sample(range(101, 199), count)
    return [{
        "number": number, "customer": (name := r.choice(CUSTOMERS)), "country": home[name], "day": r.randint(3, 9),
        "total": r.randint(8, 130), "paid": r.random() < 0.7, "express": r.random() < 0.25,
    } for number in numbers]


def make(seed: int) -> Item:
    r = rng("records", seed)
    hard = seed == HARD["records"]
    count = 38 if hard else (16, 19, 22)[seed % 3]
    while True:
        orders, rules = _orders(r, count), variant(r)
        items = parcels(orders, rules)
        good, bad = [p for p in items if kept(p, rules)], [p for p in items if not kept(p, rules)]
        many = [p for p in items if p["count"] > 1]
        final = arrange(good, rules)
        text = labels(final, rules)
        banned = [p for p in items if p["country"] == rules["banned"]]
        plain = [p for p in good if not p["express"]]
        if (len({(p["day"], p["total"]) for p in plain}) == len(plain) and (8 if hard else 3) <= len(many) <= (12 if hard else 5) and (15 if hard else 9) <= len(good) <= (20 if hard else 13)
                and 4 <= len(bad) and any(not p["paid"] and any(o["paid"] for o in orders if (o["customer"], o["day"]) == (
                    p["customer"], p["day"])) for p in many)
                and any(p["express"] for p in bad) and any(p in good for p in banned)
                and any(p["express"] and not (p["paid"] and p["total"] >= rules["least"]) for p in good)
                and any(p["total"] >= rules["least"] > min(o["total"] for o in orders if (o["customer"], o["day"]) == (
                    p["customer"], p["day"])) for p in many if p in good)
                and len({p["day"] for p in plain}) < len(plain) - 1
                and 2 <= sum(a["country"] == b["country"] for a, b in zip(final, final[1:])) <= 6):
            break
    table = "\n".join(f"  {o['number']}  {o['customer']:<8} {o['country']}  May {o['day']}  {o['total']:>4}  "
                      f"{'paid' if o['paid'] else 'open':<4}  {'express' if o['express'] else ''}".rstrip() for o in orders)
    short = [p for p, line in zip(final, text) if not line.endswith(p["country"])]
    prompt = f"""An office prints labels for these orders. Each line shows the number, the customer, the country, the day, the total, whether the order is paid or still open, and whether it is express.

{table}

The rules:

1. All orders of the same customer on the same day form one parcel. The number of a parcel is the {rules['number']} number of its orders, and its total is the sum of their totals. A parcel is paid only if all of its orders are paid. It is express if at least one of its orders is express. An order without such a partner is a parcel by itself. All rules below are about parcels, not about single orders.
2. Parcels that are not paid are left out.
3. Parcels with a total below {rules['least']} are left out.
4. Express parcels are never left out because of rule 2 or rule 3.
5. Parcels to {rules['banned']} are left out, express or not. The only exception are parcels to {rules['banned']} that are paid and have a total of more than {rules['over']}: they are kept.
6. The parcels that are kept are put in this order: first all express parcels, the lowest number first. Then all others by day, the {rules['days']} day first, and within the same day the {rules['within']} total first.
7. A label starts with the first two letters of the customer, a hyphen and the number of the parcel, for example Ab-105.
8. If the parcel consists of several orders, a plus sign and the number of these orders follow directly, for example Ab-105+2.
9. In the finished order, every {'third' if rules['every'] == 3 else 'fourth'} label (number {rules['every']}, {rules['every'] * 2} and so on) then gets -X, for example Ab-105-X.
10. At the end comes a hyphen and the country, for example Ab-105-DE or Ab-105+2-X-DE. This part is missing if the parcel directly before in the finished order goes to the same country.

1. labels: give all labels in the finished order.
2. out: give the numbers of all parcels that are left out.
3. total: what is the sum of the totals of all parcels whose label shows no country?""" + ending(
        {"labels": ["Ab-105-DE", "Cd-110+2"], "out": [101, 102], "total": 100})
    return Item(prompt, {"labels": each(text), "out": chosen([p["number"] for p in bad]),
                         "total": value(sum(p["total"] for p in short))})
