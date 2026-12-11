"""Daftar dan masuk. Login Google dan reset sandi lewat email belum tersedia."""

from __future__ import annotations

from fastapi import APIRouter, Request, status

from ..core.clock import utcnow
from ..core.errors import ApiError
from ..core.security import create_access_token
from ..db.models import User
from ..deps import Clock, DbSession, SettingsDep
from ..schemas.common import error_responses
from ..schemas.users import LoginIn, RegisterIn, TokenOut, UserOut
from ..services import devices, users

router = APIRouter(prefix="/auth", tags=["Akun"])


def token_out(request: Request, user: User) -> TokenOut:
    settings = request.app.state.settings
    # Token memakai jam asli (bukan jam app), supaya masa berlakunya selalu benar.
    token = create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        secret=request.app.state.jwt_secret,
        minutes=settings.access_token_minutes,
        now=utcnow(),
    )
    return TokenOut(
        access_token=token, expires_in=settings.access_token_minutes * 60, user=UserOut.model_validate(user)
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    response_model=TokenOut,
    responses=error_responses(409, 422),
    summary="Daftar akun baru",
)
async def register(
    payload: RegisterIn, request: Request, db: DbSession, settings: SettingsDep, clock: Clock
) -> TokenOut:
    now = clock()
    user = await users.create_user(db, payload, iterations=settings.password_iterations, now=now)
    await devices.link(db, user.id, now)  # akun terakhir yang masuk jadi pemilik alat
    return token_out(request, user)


@router.post("/login", response_model=TokenOut, responses=error_responses(401, 422, 429), summary="Masuk")
async def login(payload: LoginIn, request: Request, db: DbSession, settings: SettingsDep, clock: Clock) -> TokenOut:
    limiter = request.app.state.login_limiter
    key = f"{request.client.host if request.client else '-'}|{payload.email}"
    wait = limiter.retry_after(key)
    if wait:
        raise ApiError(
            429,
            f"Terlalu banyak percobaan masuk. Tunggu {wait} detik lalu coba lagi.",
            "too_many_attempts",
            headers={"Retry-After": str(wait)},
        )
    user = await users.authenticate(db, payload.email, payload.password, iterations=settings.password_iterations)
    if user is None:
        limiter.fail(key)
        raise ApiError(
            401,
            "Email atau kata sandi salah. Cek lagi, atau daftar dulu kalau belum punya akun.",
            "invalid_credentials",
        )
    limiter.reset(key)
    await devices.link(db, user.id, clock())
    return token_out(request, user)
