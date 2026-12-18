from haggle import engine as e


def test_deal_inside_both_limits_and_verified():
    r = e.run_scenario("laptops", "balanced", "balanced")
    assert r["agreed"] and e.verify(r["transcript"])
    d = r["deal"]
    assert 880 <= d["price"] <= 1150 and r["efficiency"] > 50


def test_no_zopa_no_deal():
    r = e.run_scenario("no-deal")
    assert not r["agreed"] and not r["zopa"]


def test_tampering_detected():
    r = e.run_scenario("freight")
    r["transcript"][1]["terms"]["price"] = 1
    assert not e.verify(r["transcript"])


def test_tough_buyer_beats_soft_seller():
    hard = e.run_scenario("laptops", "boulware", "conceder")
    soft = e.run_scenario("laptops", "conceder", "boulware")
    assert hard["utility"]["buyer"] > soft["utility"]["buyer"]


def test_http_session_protocol():
    s = e.Session("laptops", "seller", "balanced", 12)
    st = s.offer({"price": 1240, "delivery_days": 27, "warranty_months": 12})
    assert st["done"] and st["done"]["agreed"]  # generous offer is taken
    s2 = e.Session("laptops")
    st2 = s2.offer({"price": 800, "delivery_days": 5, "warranty_months": 36})
    assert not st2["done"] and st2["transcript"][-1]["type"] == "offer"
