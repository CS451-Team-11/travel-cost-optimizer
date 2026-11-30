import pytest

from app.services.splits import (
    Expense,
    Settlement,
    compute_balances,
    simplify_debts,
    split_equal,
    split_trip,
)

pytestmark = pytest.mark.unit


def test_equal_split_sums_exactly():
    shares = split_equal(1000, [3, 1, 2])  # $10.00 / 3
    assert sum(shares.values()) == 1000
    assert shares == {1: 334, 2: 333, 3: 333}


def test_equal_split_ignores_duplicates_and_rejects_empty():
    assert split_equal(100, [1, 1, 2]) == {1: 50, 2: 50}
    with pytest.raises(ValueError):
        split_equal(100, [])


def test_trip_split_everyone_owes_driver():
    shares, transfers = split_trip(90.00, driver_id=1, member_ids=[1, 2, 3])
    assert shares == {1: 3000, 2: 3000, 3: 3000}
    assert {(t.from_id, t.to_id, t.amount_cents) for t in transfers} == {
        (2, 1, 3000),
        (3, 1, 3000),
    }


def test_trip_split_adds_driver_if_missing_from_members():
    shares, _ = split_trip(60.00, driver_id=1, member_ids=[2])
    assert shares == {1: 3000, 2: 3000}


def test_solo_trip_has_no_transfers():
    shares, transfers = split_trip(42.50, driver_id=1, member_ids=[1])
    assert shares == {1: 4250} and transfers == []


def test_settlement_reduces_debt():
    exp = [Expense(1, 9000, (1, 2, 3))]
    b = compute_balances(exp, [Settlement(from_id=2, to_id=1, amount_cents=3000)])
    assert b == {1: 3000, 2: 0, 3: -3000}
    assert simplify_debts(b)[0].from_id == 3


def test_multiple_expenses_net_out():
    # A paid 60 for A,B ; B paid 60 for A,B -> even
    exp = [Expense(1, 6000, (1, 2)), Expense(2, 6000, (1, 2))]
    b = compute_balances(exp)
    assert b == {1: 0, 2: 0}
    assert simplify_debts(b) == []


def test_simplify_uses_few_transfers_and_settles_all():
    balances = {1: 5000, 2: -2000, 3: -3000, 4: 0}
    transfers = simplify_debts(balances)
    assert len(transfers) == 2
    net = dict(balances)
    for t in transfers:
        net[t.from_id] += t.amount_cents
        net[t.to_id] -= t.amount_cents
    assert all(v == 0 for v in net.values())


def test_simplify_rejects_unbalanced():
    with pytest.raises(ValueError):
        simplify_debts({1: 100, 2: -50})


def test_build_trip_split_tracks_payments():
    from app.services.splits import build_trip_split

    rows, transfers = build_trip_split(
        9000, driver_id=1, member_ids=[2, 3], payments=[Settlement(2, 1, 3000)]
    )
    by_id = {r.user_id: r for r in rows}
    assert by_id[1].owed_cents == 0
    assert (by_id[2].share_cents, by_id[2].paid_cents, by_id[2].owed_cents) == (3000, 3000, 0)
    assert by_id[3].owed_cents == 3000
    assert [(t.from_id, t.to_id, t.amount_cents) for t in transfers] == [(3, 1, 3000)]


def test_build_trip_split_zero_total():
    from app.services.splits import build_trip_split

    rows, transfers = build_trip_split(0, 1, [2], [])
    assert all(r.owed_cents == 0 for r in rows) and transfers == []
