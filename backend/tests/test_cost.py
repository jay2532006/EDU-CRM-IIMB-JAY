import pytest
from conftest import Desk

from educrm import cost, settings

DEFAULTS = {k: i.default for k, i in cost.ASSUMPTIONS.items()}


def test_medium_use_matches_a_sum_done_by_hand():
    result = cost.per_seat(DEFAULTS, "medium")
    # 7150/30, 300 min x 0.80, $50 plan / 30, 100 x 0.20, 150 x 0.115 + 20 x 0.8631 + (9000 - 1000)/30 x 0.115, 400 x (1500 x 0.30 + 400 x 2.50)/1M dollars
    by_hand = {"Fixed cost": 238.33, "Phone calls": 240, "Browser calls": 154.82, "SMS": 20, "WhatsApp": 65.18, "AI briefs": 53.88}
    assert result["lines"] == pytest.approx(by_hand, abs=0.01)
    assert result["total"] == pytest.approx(772.20, abs=0.02)
    # 600 minutes by phone cost 480. The same minutes in the browser fit in the $50 plan.
    assert result["calls"] == pytest.approx({"phone": 480, "now": 394.82, "browser": 154.82}, abs=0.01)


@pytest.mark.parametrize("minutes, gigabytes, dollars", [
    (0, 0, 0), (5_000, 50, 0), (5_001, 1, 50), (10, 51, 50), (150_000, 250, 50), (250_000, 250, 100), (150_000, 350, 62)])
def test_livekit_plan_limits(minutes, gigabytes, dollars):
    assert cost.media_dollars(minutes, gigabytes) == pytest.approx(dollars)


def test_free_whatsapp_replies_never_become_a_credit():
    assert cost.per_seat(DEFAULTS | {"wa_service": 1, "wa_utility": 0, "wa_marketing": 0}, "low")["lines"]["WhatsApp"] == 0


def test_a_manager_changes_a_number_and_puts_it_back():
    meera = Desk("cost-pc").sign_in("meera")
    before = meera.get("/api/cost").json()
    assert [x["level"] for x in before["levels"]] == ["low", "medium", "high"] and before["gst"] == 18
    after = meera.post("/api/cost", json={"key": "sms_rate", "value": 0.5}).json()
    assert after["levels"][0]["lines"]["SMS"] == 50 and after["levels"][0]["total"] == pytest.approx(before["levels"][0]["total"] + 30)
    assert meera.get("/api/cost").json() == after
    assert meera.post("/api/cost", json={}).json() == before


@pytest.mark.parametrize("body, status", [
    ({"key": "seats", "value": 0}, 422), ({"key": "browser_share", "value": 101}, 422), ({"key": "sms", "value": -1}, 422), ({"key": "nope", "value": 1}, 404)])
def test_impossible_numbers_are_refused(body, status):
    meera = Desk("cost-pc-2").sign_in("meera")
    assert meera.post("/api/cost", json=body).status_code == status
    assert meera.post("/api/cost", content='{"key": "seats", "value": NaN}', headers={"content-type": "application/json"}).status_code == 422


@pytest.mark.parametrize("username", ["priya", "arjun"])
def test_only_a_manager_sees_the_cost(username):
    browser = Desk(f"cost-{username}").sign_in(username)
    assert browser.get("/api/cost").status_code == browser.post("/api/cost", json={}).status_code == 403


def test_the_cost_sheet_says_what_the_formula_says():
    page = (settings.ROOT / "docs" / "COST_MODEL.md").read_text("utf-8")

    def row(label, amounts, bold=False):
        cells = [f"{x:,.0f}" for x in amounts]
        return f"| {label} | " + " | ".join(f"**{c}**" if bold else c for c in cells) + " |"

    levels = [cost.per_seat(DEFAULTS, level) for level in cost.LEVELS]
    for line in levels[0]["lines"]:
        assert row(line, [x["lines"][line] for x in levels]) in page
    totals = [x["total"] for x in levels]
    assert row("**Total before GST**", totals, True) in page and row("**Total with 18% GST**", [t * 1.18 for t in totals], True) in page
    for label, change in (("Half the calls in the browser (the figure above)", {}), ("All calls by phone", {"browser_share": 0}), ("All calls in the browser", {"browser_share": 100}),
                          ("All calls in the browser, briefs by rules instead of Gemini", {"browser_share": 100, "briefs": 0})):
        total = cost.per_seat(DEFAULTS | change, "medium")["total"]
        assert row(label, [total, total * 1.18]) in page
    assert f"₹{cost.per_seat(DEFAULTS | {'seats': 100}, 'medium')['total']:.0f} a seat" in page
    assert f"₹{cost.per_seat(DEFAULTS | {'browser_share': 100}, 'low')['total']:.0f} a seat instead of ₹{totals[0]:.0f}" in page
