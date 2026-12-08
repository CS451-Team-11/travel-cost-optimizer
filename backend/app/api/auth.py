from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import display_name, get_current_user
from app.core.security import create_access_token, hash_password, verify_password
from app.db.session import get_db
from app.models import User, UserCredentials, UserProfile
from app.schemas.auth import (
    AuthResponse,
    ChangePasswordRequest,
    LoginRequest,
    ProfileOut,
    ProfileUpdate,
    RegisterRequest,
    UserOut,
)

router = APIRouter(prefix="/auth", tags=["auth"])


def _user_out(user: User) -> UserOut:
    return UserOut(id=user.id, email=user.email, name=display_name(user))


@router.post("/register", response_model=AuthResponse, status_code=201)
def register(body: RegisterRequest, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email)):
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(email=body.email)
    user.profile = UserProfile(first_name=body.name)
    user.credentials = UserCredentials(password_hash=hash_password(body.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return AuthResponse(access_token=create_access_token(user.id), user=_user_out(user))


@router.post("/login", response_model=AuthResponse)
def login(body: LoginRequest, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == body.email))
    if (
        user is None
        or user.credentials is None
        or not verify_password(body.password, user.credentials.password_hash)
    ):
        raise HTTPException(status_code=401, detail="Incorrect email or password.")
    return AuthResponse(access_token=create_access_token(user.id), user=_user_out(user))


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return _user_out(user)


def _profile_out(user: User) -> ProfileOut:
    p = user.profile
    return ProfileOut(
        email=user.email,
        first_name=display_name(user),
        last_name=p.last_name if p else None,
        bio=p.bio if p else None,
    )


@router.get("/profile", response_model=ProfileOut)
def get_profile(user: User = Depends(get_current_user)):
    return _profile_out(user)


@router.put("/profile", response_model=ProfileOut)
def update_profile(
    body: ProfileUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if user.profile is None:
        user.profile = UserProfile()
    user.profile.first_name = body.first_name
    user.profile.last_name = body.last_name
    user.profile.bio = body.bio
    db.commit()
    db.refresh(user)
    return _profile_out(user)


@router.post("/change-password", status_code=204)
def change_password(
    body: ChangePasswordRequest,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    creds = user.credentials
    if creds is None or not verify_password(body.current_password, creds.password_hash):
        raise HTTPException(status_code=400, detail="Your current password is incorrect.")
    if body.new_password == body.current_password:
        raise HTTPException(status_code=400, detail="Choose a password different from your current one.")
    creds.password_hash = hash_password(body.new_password)
    db.commit()
    return Response(status_code=204)
