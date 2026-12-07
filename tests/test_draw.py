import random

from app.draw import make_draw
from app.main import current_year
from tests.conftest import PASS_A, PASS_B, pid


# ---- the draw itself ----------------------------------------------------------
def check(pairs, names, history=()):
    house = dict(names)
    assert sorted(pairs) == sorted(pairs.values()) == sorted(house)
    for g, r in pairs.items():
        assert g != r
        assert not (house[g] and house[g].lower() == house[r].lower())
        for past in history:
            assert past.get(g) != r


def test_draw_follows_rules_many_times():
    names = [(1, "Smiths"), (2, "smiths"), (3, ""), (4, "Lees"), (5, "Lees"), (6, ""), (7, "")]
    last = {1: 3, 2: 4, 3: 6, 4: 1, 5: 7, 6: 2, 7: 5}
    for seed in range(300):
        pairs, avoided = make_draw(names, [last], rng=random.Random(seed))
        assert avoided == 1
        check(pairs, names, [last])


def test_three_people_avoid_last_year():
    names = [(1, ""), (2, ""), (3, "")]
    last = {1: 2, 2: 3, 3: 1}
    for seed in range(50):
        pairs, _ = make_draw(names, [last], rng=random.Random(seed))
        assert pairs == {1: 3, 3: 2, 2: 1}


def test_impossible_draw_fails_unless_repeats_allowed():
    names = [(1, "A"), (2, "B"), (3, "B")]  # 2 and 3 both must give to 1
    assert make_draw(names, [])[0] is None
    two = [(1, ""), (2, "")]
    assert make_draw(two, [{1: 2, 2: 1}])[0] is None
    pairs, avoided = make_draw(two, [{1: 2, 2: 1}], allow_repeats=True)
    assert pairs == {1: 2, 2: 1} and avoided == 0


def test_older_years_are_dropped_only_when_needed():
    names = [(1, ""), (2, ""), (3, "")]
    last, before = {1: 2, 2: 3, 3: 1}, {1: 3, 3: 2, 2: 1}  # together they rule out everything
    pairs, avoided = make_draw(names, [last, before])
    assert avoided == 1
    check(pairs, names, [last])


def test_missing_last_year_still_counts_as_last_year():
    names = [(1, ""), (2, ""), (3, "")]
    pairs, avoided = make_draw(names, [{}, {1: 2, 2: 3, 3: 1}])
    assert avoided == 2 and pairs == {1: 3, 3: 2, 2: 1}


# ---- through the site ---------------------------------------------------------
def family(app, db, browser, names=("Alice", "Bob", "Carol", "Dave")):
    bs = {}
    for n in names:
        b = browser()
        b.enter(PASS_A)
        b.join(n, "1234")
        bs[n] = b
    return bs


def test_admin_builds_draws_and_people_see_only_their_own(app, db, browser):
    bs = family(app, db, browser)
    admin = bs["Alice"]
    for n, h in [("Alice", "Smith"), ("Bob", "Smith"), ("Carol", ""), ("Dave", ""), ("Erin", "")]:
        admin.post("/admin/draw/names", {"name": n, "household": h})
    gid = app.state.group_a
    names = {n["name"]: n for n in db.draw_names(gid)}
    # Names that match an account exactly are matched automatically.
    assert names["Alice"]["person_id"] == pid(db, gid, "Alice")
    assert names["Erin"]["person_id"] is None

    admin.post("/admin/draw/run")
    pairs = db.draw_pairs(gid, current_year())
    assert len(pairs) == 5
    assert pairs[names["Alice"]["id"]] != names["Bob"]["id"]

    by_id = {n["id"]: n["name"] for n in names.values()}
    for who in ("Alice", "Bob", "Carol", "Dave"):
        page = bs[who].get("/").text
        mine = by_id[pairs[names[who]["id"]]]
        assert "buying for" in page and mine in page.split("buying for")[1].split("</p>")[1]
        # Nobody's page names anyone else's pick (beyond the people list itself).
        assert page.count("buying for") == 1

    # The admin page never reveals this year's pairs.
    adm = admin.get("/admin/draw").text
    assert "draw-name\"" not in adm and "bought for" not in adm


def test_unmatched_person_is_told_to_wait_and_can_be_linked(app, db, browser):
    bs = family(app, db, browser, ("Alice", "Bob", "Carol", "Grandpa Joe"))
    admin = bs["Alice"]
    for n in ("Alice", "Bob", "Carol", "Joe"):
        admin.post("/admin/draw/names", {"name": n})
    gid = app.state.group_a
    assert "been drawn yet" in bs["Bob"].get("/").text
    admin.post("/admin/draw/run")
    joe_page = bs["Grandpa Joe"].get("/").text
    assert "match your account" in joe_page
    joe = db.draw_name_by_name(gid, "Joe")
    admin.post(f"/admin/draw/names/{joe['id']}/link", {"person_id": pid(db, gid, "Grandpa Joe")})
    assert "buying for" in bs["Grandpa Joe"].get("/").text


def test_draw_avoids_last_years_typed_in_picks(app, db, browser):
    bs = family(app, db, browser, ("Alice", "Bob", "Carol"))
    admin = bs["Alice"]
    for n in ("Alice", "Bob", "Carol"):
        admin.post("/admin/draw/names", {"name": n})
    gid, year = app.state.group_a, current_year()
    ids = {n["name"]: n["id"] for n in db.draw_names(gid)}
    admin.post(f"/admin/draw/history/{year - 1}",
               {f"n{ids['Alice']}": ids["Bob"], f"n{ids['Bob']}": ids["Carol"], f"n{ids['Carol']}": ids["Alice"]})
    assert db.draw_pairs(gid, year - 1) == {ids["Alice"]: ids["Bob"], ids["Bob"]: ids["Carol"], ids["Carol"]: ids["Alice"]}
    admin.post("/admin/draw/run")
    assert db.draw_pairs(gid, year) == {ids["Alice"]: ids["Carol"], ids["Carol"]: ids["Bob"], ids["Bob"]: ids["Alice"]}
    # This year can't be typed in or viewed as "history".
    assert admin.get(f"/admin/draw/history/{year}").status_code == 404


def test_names_locked_after_draw_and_undo(app, db, browser):
    bs = family(app, db, browser, ("Alice",))
    admin = bs["Alice"]
    for n in ("Alice", "Bob", "Carol"):
        admin.post("/admin/draw/names", {"name": n})
    admin.post("/admin/draw/run")
    admin.post("/admin/draw/names", {"name": "Late Larry"})
    gid = app.state.group_a
    assert db.draw_name_by_name(gid, "Late Larry") is None
    admin.post("/admin/draw/undo")
    assert db.draw_pairs(gid, current_year()) == {}
    admin.post("/admin/draw/names", {"name": "Late Larry"})
    assert db.draw_name_by_name(gid, "Late Larry") is not None


def test_impossible_draw_offers_repeats(app, db, browser):
    bs = family(app, db, browser, ("Alice",))
    admin = bs["Alice"]
    for n, h in [("Alice", "X"), ("Bob", "X"), ("Carol", "")]:
        admin.post("/admin/draw/names", {"name": n, "household": h})
    r = admin.post("/admin/draw/run")
    assert "no way to draw" in r.text and "allowing repeats" in r.text
    assert db.draw_pairs(app.state.group_a, current_year()) == {}


def test_draw_admin_only_and_group_isolated(app, db, browser):
    bs = family(app, db, browser, ("Alice", "Bob"))
    bs["Alice"].post("/admin/draw/names", {"name": "Alice"})
    assert bs["Bob"].get("/admin/draw").status_code == 403
    assert bs["Bob"].post("/admin/draw/run").status_code == 403
    other = browser()
    other.enter(PASS_B)
    other.join("Zed")  # admin of group B
    nid = db.draw_names(app.state.group_a)[0]["id"]
    assert other.post(f"/admin/draw/names/{nid}/delete").status_code == 404
    assert other.post(f"/admin/draw/names/{nid}/link", {"person_id": pid(db, app.state.group_b, "Zed")}).status_code == 404
    # An admin can't link a name to someone from another exchange.
    zed = pid(db, app.state.group_b, "Zed")
    assert bs["Alice"].post(f"/admin/draw/names/{nid}/link", {"person_id": zed}).status_code == 404
