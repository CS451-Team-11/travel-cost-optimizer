"""Splitwise-style expense splitting for shared trips.

Pure functions, no database or network. All money is integer cents so shares
always add up exactly. Conventions:

* balance > 0  -> the person is owed money
* balance < 0  -> the person owes money
* Everyone on the trip (driver included) pays an equal share of the trip cost;
  the driver is the one who pays at the pump/toll, so the others owe the driver.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Expense:
    payer_id: int
    amount_cents: int
    participant_ids: tuple[int, ...]


@dataclass(frozen=True)
class Settlement:
    """A payment already made: `from_id` paid `to_id` (marked as paid)."""

    from_id: int
    to_id: int
    amount_cents: int


@dataclass(frozen=True)
class Transfer:
    from_id: int
    to_id: int
    amount_cents: int


def dollars_to_cents(amount: float) -> int:
    return round(amount * 100)


def split_equal(amount_cents: int, member_ids: list[int]) -> dict[int, int]:
    """Split evenly; leftover cents go one each to the lowest ids, so the shares
    always sum to `amount_cents` and the result is deterministic."""
    if amount_cents < 0:
        raise ValueError("amount_cents must be >= 0")
    members = sorted(set(member_ids))
    if not members:
        raise ValueError("need at least one member")
    base, extra = divmod(amount_cents, len(members))
    return {m: base + (1 if i < extra else 0) for i, m in enumerate(members)}


def compute_balances(
    expenses: list[Expense], settlements: list[Settlement] | None = None
) -> dict[int, int]:
    balances: dict[int, int] = {}

    def add(user: int, cents: int) -> None:
        balances[user] = balances.get(user, 0) + cents

    for e in expenses:
        add(e.payer_id, e.amount_cents)
        for uid, share in split_equal(e.amount_cents, list(e.participant_ids)).items():
            add(uid, -share)
    for s in settlements or []:
        add(s.from_id, s.amount_cents)  # payer of a settlement owes less
        add(s.to_id, -s.amount_cents)
    return balances


def simplify_debts(balances: dict[int, int]) -> list[Transfer]:
    """Fewest-ish payments that settle everyone (greedy: biggest debtor pays
    biggest creditor). Balances must sum to zero."""
    if sum(balances.values()) != 0:
        raise ValueError("balances must sum to zero")
    debtors = sorted(((-b, u) for u, b in balances.items() if b < 0), reverse=True)
    creditors = sorted(((b, u) for u, b in balances.items() if b > 0), reverse=True)
    debtors = [list(d) for d in debtors]
    creditors = [list(c) for c in creditors]
    transfers: list[Transfer] = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        pay = min(debtors[i][0], creditors[j][0])
        transfers.append(Transfer(debtors[i][1], creditors[j][1], pay))
        debtors[i][0] -= pay
        creditors[j][0] -= pay
        if debtors[i][0] == 0:
            i += 1
        if creditors[j][0] == 0:
            j += 1
    return transfers


def split_trip(
    total_cost: float, driver_id: int, member_ids: list[int]
) -> tuple[dict[int, int], list[Transfer]]:
    """Trip total in dollars -> (each member's share in cents, who owes the driver).

    The driver fronts the whole cost and everyone, driver included, shares equally.
    """
    members = sorted(set(member_ids) | {driver_id})
    total = dollars_to_cents(total_cost)
    shares = split_equal(total, members)
    balances = compute_balances([Expense(driver_id, total, tuple(members))])
    return shares, simplify_debts(balances)


@dataclass(frozen=True)
class MemberSplit:
    user_id: int
    share_cents: int  # this person's equal share of the trip
    paid_cents: int  # already paid back to the driver
    owed_cents: int  # still owed to the driver (0 for the driver)


def build_trip_split(
    total_cents: int,
    driver_id: int,
    member_ids: list[int],
    payments: list[Settlement],
) -> tuple[list[MemberSplit], list[Transfer]]:
    """Current state of a trip's split: per-member shares and what is still owed.

    The driver fronts `total_cents`; everyone (driver included) shares equally.
    `payments` are what members have already marked as paid.
    """
    members = sorted(set(member_ids) | {driver_id})
    shares = split_equal(total_cents, members)
    balances = compute_balances(
        [Expense(driver_id, total_cents, tuple(members))], payments
    )
    rows = []
    for uid in members:
        paid = sum(p.amount_cents for p in payments if p.from_id == uid)
        owed = 0 if uid == driver_id else max(0, -balances.get(uid, 0))
        rows.append(MemberSplit(uid, shares[uid], paid, owed))
    return rows, simplify_debts(balances)
