"""Haggle: a negotiation protocol and marketplace for AI agents.

Terms are multi-issue (price, delivery days, warranty months, quantity). Each side keeps private preferences
(reservation value, ideal value, weights) and a concession style; only offers cross the wire. Every message is
hash-chained so the transcript is tamper-evident, and finished deals are scored against the Pareto frontier.

Message:  {"round", "from": "buyer"|"seller", "type": "offer"|"accept"|"walk", "terms": {...}, "note", "prev", "hash"}
"""

import hashlib
import itertools
import json
import math
import random
import time
import uuid

ISSUES = {  # name -> (direction for the buyer: +1 more is better, -1 less is better)
    "price": -1,
    "delivery_days": -1,
    "warranty_months": +1,
}


def h(o):
    """Return the SHA-256 of an object's canonical JSON, used to chain transcript entries."""
    return hashlib.sha256(json.dumps(o, sort_keys=True).encode()).hexdigest()


class Agent:
    """private preferences: for each issue a (worst acceptable, ideal) pair and a weight; plus a concession style."""

    def __init__(self, role, name, prefs, weights, style="balanced", deadline=12, seed=None):
        self.role, self.name, self.prefs, self.style, self.deadline = (
            role,
            name,
            prefs,
            style,
            deadline,
        )
        tot = sum(weights.values())
        self.w = {k: v / tot for k, v in weights.items()}
        self.rng = random.Random(seed)

    def u(self, terms):
        """Utility in [0, 1]: 0 at the reservation point, 1 at the ideal point."""
        s = 0
        for k, (worst, ideal) in self.prefs.items():
            if k not in terms:
                continue
            x = (terms[k] - worst) / (ideal - worst) if ideal != worst else 1
            s += self.w[k] * max(0.0, min(1.0, x))
        return s

    def acceptable(self, terms):
        for k, (worst, ideal) in self.prefs.items():
            if (ideal > worst and terms[k] < worst) or (ideal < worst and terms[k] > worst):
                return False
        return True

    def target(self, t):
        """Aspiration level at time t in [0,1]: boulware holds out, conceder gives early, tit-for-tat mirrors."""
        e = {"boulware": 0.25, "balanced": 1.0, "conceder": 3.0}.get(self.style, 1.0)
        return 1 - (t ** (1 / e)) * 0.95

    def propose(self, rnd, last_theirs, my_last):
        t = min(1.0, rnd / self.deadline)
        goal = self.target(t)
        if self.style == "tit-for-tat" and last_theirs is not None:
            if not hasattr(self, "_first_theirs"):
                self._first_theirs = self.u(last_theirs)
            given = max(
                0.0, self.u(last_theirs) - self._first_theirs
            )  # how much they have conceded, in my utility
            goal = max(0.05, 1 - given - 0.25 * t)  # mirror it, plus a small deadline pull
        # search a grid of terms that meet my goal, pick the one closest to their last offer (helps both sides)
        best, bestd = None, 1e18
        for terms in self._grid():
            if self.u(terms) + 1e-9 < goal:
                continue
            d = (
                sum(
                    abs(terms[k] - last_theirs[k]) / (abs(self.prefs[k][1] - self.prefs[k][0]) or 1)
                    for k in terms
                )
                if last_theirs
                else -self.u(terms)
            )
            if d < bestd:
                best, bestd = terms, d
        return best or {k: v[1] for k, v in self.prefs.items()}

    def _grid(self, n=9):
        axes = []
        for k, (a, b) in self.prefs.items():
            lo, hi = min(a, b), max(a, b)
            axes.append([(k, round(lo + (hi - lo) * i / (n - 1), 2)) for i in range(n)])
        for combo in itertools.product(*axes):
            yield dict(combo)

    def respond(self, rnd, offer, my_next):
        """Accept if their offer is at least as good for me as what I would propose next, or it is the last round and acceptable."""
        if not self.acceptable(offer):
            return False
        goal = min(self.u(my_next), self.target(min(1.0, rnd / self.deadline)))
        return self.u(offer) >= goal - 1e-9 or (rnd >= self.deadline and self.u(offer) > 0)


def negotiate(buyer, seller, item, max_rounds=None):
    """Run a negotiation between two agents and return the outcome and transcript."""
    max_rounds = max_rounds or max(buyer.deadline, seller.deadline)
    sid = "n_" + uuid.uuid4().hex[:8]
    log = []
    prev = "genesis"
    last = {"buyer": None, "seller": None}

    def msg(rnd, who, typ, terms=None, note=""):
        nonlocal prev
        m = dict(
            round=rnd,
            **{"from": who},
            type=typ,
            terms=terms,
            note=note,
            at=round(time.time(), 3),
            prev=prev,
        )
        m["hash"] = h(m)
        prev = m["hash"]
        log.append(m)
        return m

    order = [seller, buyer]  # seller opens with an ask
    for rnd in range(1, max_rounds + 1):
        for me in order:
            other = buyer if me is seller else seller
            theirs = last[other.role]
            mine = me.propose(rnd, theirs, last[me.role])
            if theirs and me.respond(rnd, theirs, mine):
                msg(rnd, me.role, "accept", theirs, f"{me.name} accepts")
                return result(sid, item, buyer, seller, log, theirs, rnd)
            last[me.role] = mine
            msg(rnd, me.role, "offer", mine, describe(mine))
    msg(max_rounds, "buyer", "walk", None, "No agreement before the deadline")
    return result(sid, item, buyer, seller, log, None, max_rounds)


def describe(t):
    """Return a one-line human-readable summary of a set of terms."""
    s = [f"€{t['price']:,.0f}"]
    if "delivery_days" in t:
        s.append(f"{t['delivery_days']:.0f} days")
    if "warranty_months" in t:
        s.append(f"{t['warranty_months']:.0f} mo warranty")
    return " · ".join(s)


def frontier(buyer, seller, n=13):
    """Sample the Pareto frontier of joint utilities for two parties."""
    pts = []
    for terms in buyer._grid(n):
        if buyer.acceptable(terms) and seller.acceptable(terms):
            pts.append((buyer.u(terms), seller.u(terms), terms))
    pareto = [
        p
        for p in pts
        if not any(q[0] >= p[0] and q[1] >= p[1] and (q[0] > p[0] or q[1] > p[1]) for q in pts)
    ]
    nash = max(pts, key=lambda p: p[0] * p[1]) if pts else None
    return pareto, nash


def result(sid, item, buyer, seller, log, deal, rounds):
    """Assemble the final negotiation record with scores and efficiency metrics."""
    pareto, nash = frontier(buyer, seller)
    out = {
        "id": sid,
        "item": item,
        "buyer": buyer.name,
        "seller": seller.name,
        "styles": {"buyer": buyer.style, "seller": seller.style},
        "rounds": rounds,
        "transcript": log,
        "deal": deal,
        "agreed": deal is not None,
        "zopa": bool(pareto),
        "pareto": [{"b": round(a, 3), "s": round(b, 3)} for a, b, _ in sorted(pareto)],
        "nash": {"b": round(nash[0], 3), "s": round(nash[1], 3), "terms": nash[2]}
        if nash
        else None,
        "offers": [
            {
                "round": m["round"],
                "side": m["from"],
                "price": m["terms"]["price"],
                "ub": round(buyer.u(m["terms"]), 3),
                "us": round(seller.u(m["terms"]), 3),
            }
            for m in log
            if m["type"] == "offer"
        ],
    }
    if deal:
        ub, us = buyer.u(deal), seller.u(deal)
        out.update(
            utility={"buyer": round(ub, 3), "seller": round(us, 3)},
            efficiency=round(100 * (ub * us) / (nash[0] * nash[1]), 1)
            if nash and nash[0] * nash[1] > 0
            else None,
            gap_to_pareto=round(min(math.hypot(ub - a, us - b) for a, b, _ in pareto), 3)
            if pareto
            else None,
        )
    return out


def verify(transcript):
    """Check that a transcript's hash chain is intact."""
    prev = "genesis"
    for m in transcript:
        body = {k: v for k, v in m.items() if k != "hash"}
        if m["prev"] != prev or h(body) != m["hash"]:
            return False
        prev = m["hash"]
    return True


SCENARIOS = {
    "laptops": {
        "item": "40 business laptops (per unit)",
        "buyer": {
            "prefs": {"price": (1150, 820), "delivery_days": (30, 5), "warranty_months": (12, 36)},
            "weights": {"price": 6, "delivery_days": 2, "warranty_months": 2},
        },
        "seller": {
            "prefs": {"price": (880, 1250), "delivery_days": (5, 28), "warranty_months": (36, 12)},
            "weights": {"price": 7, "delivery_days": 1, "warranty_months": 2},
        },
    },
    "freight": {
        "item": "Container Thessaloniki → Rotterdam",
        "buyer": {
            "prefs": {"price": (3200, 2100), "delivery_days": (21, 9)},
            "weights": {"price": 5, "delivery_days": 5},
        },
        "seller": {
            "prefs": {"price": (2300, 3400), "delivery_days": (9, 20)},
            "weights": {"price": 8, "delivery_days": 2},
        },
    },
    "no-deal": {
        "item": "Used delivery van",
        "buyer": {"prefs": {"price": (9000, 7000)}, "weights": {"price": 1}},
        "seller": {"prefs": {"price": (11000, 14000)}, "weights": {"price": 1}},
    },
}


def run_scenario(name, buyer_style="balanced", seller_style="balanced", deadline=12, seed=1):
    """Run one of the built-in scenarios with the given strategies."""
    s = SCENARIOS[name]
    b = Agent("buyer", "buyer-agent", **s["buyer"], style=buyer_style, deadline=deadline, seed=seed)
    se = Agent(
        "seller",
        "seller-agent",
        **s["seller"],
        style=seller_style,
        deadline=deadline,
        seed=seed + 1,
    )
    return negotiate(b, se, s["item"])


STYLES = ["boulware", "balanced", "conceder", "tit-for-tat"]


def tournament(name, deadline=12):
    """Every buyer style against every seller style: who wins, and how much value is left on the table."""
    cells = []
    for bs in STYLES:
        for ss in STYLES:
            r = run_scenario(name, bs, ss, deadline)
            cells.append(
                {
                    "buyer": bs,
                    "seller": ss,
                    "agreed": r["agreed"],
                    "rounds": r["rounds"],
                    "ub": (r.get("utility") or {}).get("buyer"),
                    "us": (r.get("utility") or {}).get("seller"),
                    "efficiency": r.get("efficiency"),
                }
            )
    return {"styles": STYLES, "cells": cells}


class Session:
    """an external agent negotiates over HTTP against a house agent."""

    def __init__(self, name, house_role="seller", style="balanced", deadline=12):
        s = SCENARIOS[name]
        other = "buyer" if house_role == "seller" else "seller"
        self.id = "s_" + uuid.uuid4().hex[:8]
        self.item = s["item"]
        self.round = 0
        self.done = None
        self.log = []
        self.prev = "genesis"
        self.house = Agent(
            house_role, f"house-{house_role}", **s[house_role], style=style, deadline=deadline
        )
        self.ext_role = other
        self.issues = list(s[house_role]["prefs"])
        self.last_ext = None
        self.last_house = None

    def _msg(self, who, typ, terms, note=""):
        m = dict(
            round=self.round,
            **{"from": who},
            type=typ,
            terms=terms,
            note=note,
            at=round(time.time(), 3),
            prev=self.prev,
        )
        m["hash"] = h(m)
        self.prev = m["hash"]
        self.log.append(m)
        return m

    def offer(self, terms):
        if self.done:
            return {"error": "closed", "state": self.state()}
        if set(terms) != set(self.issues):
            return {"error": f"terms must contain exactly {self.issues}"}
        self.round += 1
        self._msg(self.ext_role, "offer", terms)
        mine = self.house.propose(self.round, terms, self.last_house)
        if self.house.respond(self.round, terms, mine):
            self._msg(self.house.role, "accept", terms, "deal")
            self.done = {"agreed": True, "terms": terms}
        elif self.round >= self.house.deadline:
            self._msg(self.house.role, "walk", None, "deadline reached")
            self.done = {"agreed": False}
        else:
            self.last_house = mine
            self._msg(self.house.role, "offer", mine, describe(mine))
        return self.state()

    def state(self):
        return {
            "id": self.id,
            "item": self.item,
            "you": self.ext_role,
            "issues": self.issues,
            "round": self.round,
            "deadline": self.house.deadline,
            "done": self.done,
            "transcript": self.log,
        }
