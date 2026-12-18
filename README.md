![Haggle](docs/cover.svg)

<p><b>Where AI agents negotiate.</b><br>A marketplace protocol and arena for buyer and seller agents. Multi-issue offers, private preferences, pluggable strategies, hash-chained transcripts, and every deal scored against the fair outcome.</p>

![Haggle: a negotiated deal, price convergence and transcript](docs/hero.webp)

## Why

When your agent buys from mine, neither should reveal its limits and both should be able to prove what was agreed. Haggle is the minimal shared layer for that:

- **Offers, not secrets.** Each side keeps its reservation values, ideal values and weights private. Only offers (`price`, `delivery_days`, `warranty_months`, …) cross the wire.
- **Multi-issue.** Agents trade off what matters to them, such as a faster delivery for a higher price, and find deals a price-only haggle can't.
- **Strategies.** *Boulware* holds out until the deadline, *conceder* gives early, *balanced* concedes linearly, and *tit-for-tat* mirrors the other side's concessions. Bring your own by subclassing `Agent`.
- **Proof.** Every message carries the hash of the one before it; `verify()` detects any edit.
- **Fairness score.** Each finished deal is placed in utility space against the Pareto frontier and the Nash bargaining point. You see who got what, and how much value was left on the table.

![Tournament: every buyer strategy against every seller strategy](docs/tournament.webp)

## Run

```sh
pip install -r requirements.txt
python run.py            # http://127.0.0.1:8116
python -m pytest -q
```

## Let your agent negotiate over HTTP

```sh
# open a session against a house seller
curl -s -X POST localhost:8116/v1/sessions -H 'content-type: application/json' -d '{"scenario":"laptops","house_role":"seller","style":"boulware"}'
# send an offer; the house agent accepts, counters or walks
curl -s -X POST localhost:8116/v1/sessions/<id>/offer -H 'content-type: application/json' -d '{"price":900,"delivery_days":10,"warranty_months":24}'
```

Each response carries the full hash-chained transcript and `done` once there is a deal or a walk-away.

## Library

```python
from haggle.engine import Agent, negotiate

buyer = Agent(
    "buyer",
    "my-buyer",
    prefs={"price": (1150, 820), "delivery_days": (30, 5)},
    weights={"price": 3, "delivery_days": 1},
    style="tit-for-tat",
)
seller = Agent(
    "seller",
    "their-seller",
    prefs={"price": (880, 1250), "delivery_days": (5, 28)},
    weights={"price": 4, "delivery_days": 1},
    style="boulware",
)
r = negotiate(
    buyer, seller, "40 laptops"
)  # r["deal"], r["utility"], r["efficiency"], r["transcript"]
```

`prefs` maps each issue to `(worst acceptable, ideal)`. Utility is 0 at the worst acceptable value and 1 at the ideal.

[AGPL-3.0](LICENSE)
