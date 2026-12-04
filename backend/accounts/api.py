"""Account endpoints, mounted at /api/auth (docs/API.md).

Django Ninja exempts its views from Django's CSRF middleware and only checks CSRF
inside cookie-based auth. Register and login run without auth, so they call
enforce_csrf() themselves; logout and me use django_auth, which checks CSRF on
unsafe methods.
"""
from django.contrib.auth import authenticate, get_user_model, login, logout
from django.contrib.auth.password_validation import validate_password
from django.contrib.auth.validators import UnicodeUsernameValidator
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction

from audit.services import record
from django.middleware.csrf import get_token
from ninja import Router, Status
from ninja.errors import HttpError
from ninja.security import django_auth
from ninja.utils import check_csrf

from accounts.schemas import LoginIn, RegisterIn, UserOut
from config.errors import ApiError
from config.schemas import ErrorOut

router = Router(tags=["auth"])

User = get_user_model()


def enforce_csrf(request) -> None:
    if check_csrf(request) is not None:
        raise HttpError(403, "CSRF check failed.")


def _validation_messages(exc: DjangoValidationError) -> str:
    return " ".join(exc.messages)


@router.get("/csrf", response={204: None}, auth=None)
def csrf(request):
    """Set the csrftoken cookie. Send its value in the X-CSRFToken header on unsafe requests."""
    get_token(request)  # CsrfViewMiddleware then sets the cookie on the response.
    return Status(204, None)


@router.post("/register", response={201: UserOut, 403: ErrorOut, 409: ErrorOut, 422: ErrorOut}, auth=None)
def register(request, data: RegisterIn):
    enforce_csrf(request)

    username = data.username.strip()
    email = data.email.strip().lower()
    try:
        UnicodeUsernameValidator()(username)
        if "@" in username:
            raise DjangoValidationError("Username cannot contain '@'.")
    except DjangoValidationError as exc:
        raise HttpError(422, _validation_messages(exc))
    try:
        validate_email(email)
    except DjangoValidationError:
        raise HttpError(422, "Enter a valid email address.")

    if User.objects.filter(username__iexact=username).exists():
        raise HttpError(409, "That username is already taken.")
    if User.objects.filter(email__iexact=email).exists():
        raise HttpError(409, "An account with that email already exists.")

    user = User(username=username, email=email)
    try:
        validate_password(data.password, user=user)
    except DjangoValidationError as exc:
        raise HttpError(422, _validation_messages(exc))
    user.set_password(data.password)
    try:
        with transaction.atomic():
            user.save()
            record("user.registered", user=user)
    except IntegrityError:
        raise HttpError(409, "That username or email is already taken.")

    login(request, user, backend="accounts.backends.UsernameOrEmailBackend")
    return Status(201, user)


@router.post("/login", response={200: UserOut, 401: ErrorOut, 403: ErrorOut}, auth=None)
def login_view(request, data: LoginIn):
    enforce_csrf(request)
    user = authenticate(request, username=data.login.strip(), password=data.password)
    if user is None:
        record("user.login_failed", login=data.login.strip()[:150])
        raise ApiError(401, "invalid_credentials", "Invalid login or password.")
    login(request, user)
    record("user.logged_in", user=user)
    return Status(200, user)


@router.post("/logout", response={204: None, 401: ErrorOut, 403: ErrorOut}, auth=django_auth)
def logout_view(request):
    record("user.logged_out", user=request.auth)
    logout(request)
    return Status(204, None)


@router.get("/me", response={200: UserOut, 401: ErrorOut}, auth=django_auth)
def me(request):
    return Status(200, request.auth)
