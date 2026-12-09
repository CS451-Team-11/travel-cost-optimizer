import secrets

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import display_name, get_current_user
from app.db.session import get_db
from app.models import Payment, Trip, TripMember, User
from app.schemas.trip import (
    JoinRequest,
    MemberOut,
    PaymentCreate,
    SplitMemberOut,
    SplitOut,
    TransferOut,
    TripCreate,
    TripOut,
    TripUpdate,
)
from app.services.splits import Settlement, build_trip_split, dollars_to_cents

router = APIRouter(prefix="/trips", tags=["trips"])

MAX_TRAVELERS = 5  # owner + up to four passengers (matches the UI)
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O/1/I


def _new_code(db: Session) -> str:
    while True:
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
        if db.scalar(select(Trip.id).where(Trip.join_code == code)) is None:
            return code


def _normalize_code(raw: str) -> str:
    return "".join(ch for ch in raw.upper() if ch.isalnum())


def _accessible_trip(db: Session, trip_id: int, user: User) -> Trip:
    trip = db.get(Trip, trip_id)
    is_member = trip is not None and any(m.user_id == user.id for m in trip.members)
    if trip is None or not (trip.owner_id == user.id or is_member):
        raise HTTPException(status_code=404, detail="Trip not found.")
    return trip


def _member_rows(db: Session, trip: Trip) -> list[MemberOut]:
    """Owner first, then passengers in join order."""
    ids = [trip.owner_id] + [m.user_id for m in sorted(trip.members, key=lambda m: m.id)]
    users = {u.id: u for u in db.scalars(select(User).where(User.id.in_(ids)))}
    return [
        MemberOut(user_id=i, name=display_name(users[i]), is_owner=i == trip.owner_id)
        for i in ids
        if i in users
    ]


def _trip_out(db: Session, trip: Trip, user: User) -> TripOut:
    is_owner = trip.owner_id == user.id
    return TripOut(
        id=trip.id,
        name=trip.name,
        plan=trip.plan,
        owner_id=trip.owner_id,
        is_owner=is_owner,
        join_code=trip.join_code if is_owner else None,
        members=_member_rows(db, trip),
        created_at=trip.created_at,
    )


def _route(trip: Trip) -> dict:
    routes = trip.plan.get("routes") or []
    selected = trip.plan.get("selectedRouteId")
    return next((r for r in routes if r.get("id") == selected), routes[0])


def _split(db: Session, trip: Trip) -> SplitOut:
    route = _route(trip)
    total = dollars_to_cents(route["totalCost"])
    members = _member_rows(db, trip)
    payments = [
        Settlement(p.from_user_id, p.to_user_id, p.amount_cents) for p in trip.payments
    ]
    rows, transfers = build_trip_split(
        total, trip.owner_id, [m.user_id for m in members], payments
    )
    names = {m.user_id: m for m in members}
    return SplitOut(
        trip_id=trip.id,
        route_id=str(route.get("id", "")),
        total_cents=total,
        driver_id=trip.owner_id,
        members=[
            SplitMemberOut(
                user_id=r.user_id,
                name=names[r.user_id].name,
                is_owner=names[r.user_id].is_owner,
                share_cents=r.share_cents,
                paid_cents=r.paid_cents,
                owed_cents=r.owed_cents,
            )
            for r in rows
            if r.user_id in names
        ],
        transfers=[TransferOut(from_id=t.from_id, to_id=t.to_id, amount_cents=t.amount_cents) for t in transfers],
    )


@router.get("", response_model=list[TripOut])
def list_trips(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    joined = select(TripMember.trip_id).where(TripMember.user_id == user.id)
    trips = db.scalars(
        select(Trip)
        .where(or_(Trip.owner_id == user.id, Trip.id.in_(joined)))
        .order_by(Trip.id.desc())
    ).all()
    return [_trip_out(db, t, user) for t in trips]


@router.post("", response_model=TripOut, status_code=201)
def create_trip(
    body: TripCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    name = str(body.plan.get("name") or "").strip() or "Untitled trip"
    trip = Trip(owner_id=user.id, name=name[:255], plan=body.plan, join_code=_new_code(db))
    db.add(trip)
    db.commit()
    db.refresh(trip)
    return _trip_out(db, trip, user)


# Declared before "/{trip_id}" routes so "join" is never read as a trip id.
@router.post("/join", response_model=TripOut)
def join_trip(
    body: JoinRequest, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    code = _normalize_code(body.code)
    trip = db.scalar(select(Trip).where(Trip.join_code == code)) if code else None
    if trip is None:
        raise HTTPException(status_code=404, detail="That code doesn't match any trip.")
    if trip.owner_id == user.id:
        raise HTTPException(status_code=400, detail="You own this trip.")
    if not any(m.user_id == user.id for m in trip.members):
        if len(trip.members) + 1 >= MAX_TRAVELERS:
            raise HTTPException(status_code=400, detail="This trip is full.")
        db.add(TripMember(trip_id=trip.id, user_id=user.id))
        db.commit()
        db.refresh(trip)
    return _trip_out(db, trip, user)


@router.get("/{trip_id}", response_model=TripOut)
def get_trip(trip_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _trip_out(db, _accessible_trip(db, trip_id, user), user)


@router.put("/{trip_id}", response_model=TripOut)
def update_trip(
    trip_id: int,
    body: TripUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Replace the saved plan (owner only). Recorded payments are kept; the split
    is recomputed from the new total, so a member may owe more or be refunded."""
    trip = _accessible_trip(db, trip_id, user)
    if trip.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the driver can change this trip.")
    trip.plan = body.plan
    db.commit()
    db.refresh(trip)
    return _trip_out(db, trip, user)


@router.delete("/{trip_id}", status_code=204)
def delete_trip(trip_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    trip = _accessible_trip(db, trip_id, user)
    if trip.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the trip owner can delete it.")
    db.delete(trip)
    db.commit()


@router.post("/{trip_id}/join-code", response_model=TripOut)
def regenerate_code(trip_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    trip = _accessible_trip(db, trip_id, user)
    if trip.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Only the trip owner can change the code.")
    trip.join_code = _new_code(db)
    db.commit()
    db.refresh(trip)
    return _trip_out(db, trip, user)


@router.get("/{trip_id}/split", response_model=SplitOut)
def get_split(trip_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _split(db, _accessible_trip(db, trip_id, user))


@router.post("/{trip_id}/payments", response_model=SplitOut, status_code=201)
def mark_paid(
    trip_id: int,
    body: PaymentCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Mark a member's remaining share as paid to the driver."""
    trip = _accessible_trip(db, trip_id, user)
    payer_id = body.user_id if body.user_id is not None else user.id
    if payer_id != user.id and trip.owner_id != user.id:
        raise HTTPException(status_code=403, detail="You can only mark your own share as paid.")
    if payer_id == trip.owner_id:
        raise HTTPException(status_code=400, detail="The driver doesn't owe themselves.")
    if not any(m.user_id == payer_id for m in trip.members):
        raise HTTPException(status_code=404, detail="That person isn't on this trip.")
    owed = next((m.owed_cents for m in _split(db, trip).members if m.user_id == payer_id), 0)
    if owed <= 0:
        raise HTTPException(status_code=400, detail="Nothing left to pay.")
    db.add(Payment(trip_id=trip.id, from_user_id=payer_id, to_user_id=trip.owner_id, amount_cents=owed))
    db.commit()
    db.refresh(trip)
    return _split(db, trip)
