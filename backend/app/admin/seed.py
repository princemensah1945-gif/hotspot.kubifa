"""Provision an admin account (this project has no self-service signup).

Run it inside the backend container:

    python -m app.admin.seed \
        --email admin@example.com \
        --phone 0200000000

The password is *never* hard-coded or logged: values default to
`ADMIN_SEED_EMAIL` / `ADMIN_SEED_PHONE` / `ADMIN_SEED_PASSWORD` from `.env`
(via `app.core.config`), can be overridden with flags, or prompted for. Only
the Argon2id hash is written to `admin_users.password_hash`, so the plaintext
never reaches the database or source control.

The email/phone are normalised with `normalise_identifier` - the same function
the login path uses - so the seeded row is guaranteed to be findable at login.
"""

from __future__ import annotations

import argparse
import getpass
import logging
import os
import sys
from collections.abc import Sequence

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.admin.models import AdminUser
from app.admin.service import InvalidIdentifier, normalise_identifier
from app.core.config import get_settings
from app.shared.auth.password_hasher import Argon2PasswordHasher
from app.shared.persistence.base import session_scope

logger = logging.getLogger(__name__)


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    settings = get_settings()
    parser = argparse.ArgumentParser(
        prog="python -m app.admin.seed",
        description="Create or update an administrator login.",
    )
    parser.add_argument(
        "--email",
        default=settings.admin_seed_email,
        help="Login email (default: ADMIN_SEED_EMAIL).",
    )
    parser.add_argument(
        "--phone",
        default=settings.admin_seed_phone or None,
        help="Optional phone login (default: ADMIN_SEED_PHONE).",
    )
    parser.add_argument(
        "--password",
        help="Plaintext password. Default: ADMIN_SEED_PASSWORD, else prompt.",
    )
    parser.add_argument(
        "--create-only",
        action="store_true",
        help="Abort instead of updating an account that already exists.",
    )
    return parser.parse_args(argv)


def _resolve_password(raw: str | None) -> str:
    """Password precedence: --password, ADMIN_PASSWORD, .env, then prompt."""
    password = (
        raw
        or os.environ.get("ADMIN_PASSWORD")
        or get_settings().admin_seed_password
    )
    if password:
        return password
    if not sys.stdin.isatty():
        raise SystemExit(
            "No password supplied: use --password, set ADMIN_PASSWORD or "
            "ADMIN_SEED_PASSWORD, or run interactively so the script can prompt."
        )
    return getpass.getpass("Admin password: ")


def seed_admin(
    *,
    email: str,
    phone: str | None,
    password: str,
    create_only: bool = False,
) -> tuple[AdminUser, bool]:
    """Insert or update one admin row; returns (account, was_created)."""
    try:
        identifier = normalise_identifier(email)
    except InvalidIdentifier as exc:
        raise SystemExit(f"Invalid --email {email!r}: {exc.message}") from exc
    if identifier.kind != "email":
        raise SystemExit(f"--email must be an email address, got {email!r}")

    phone_value: str | None = None
    if phone:
        try:
            normalised_phone = normalise_identifier(phone)
        except InvalidIdentifier as exc:
            raise SystemExit(f"Invalid --phone {phone!r}: {exc.message}") from exc
        if normalised_phone.kind != "phone":
            raise SystemExit(f"--phone must be a phone number, got {phone!r}")
        phone_value = normalised_phone.value

    hasher = Argon2PasswordHasher()

    with session_scope() as session:
        admin = session.execute(
            select(AdminUser).where(AdminUser.email == identifier.value)
        ).scalar_one_or_none()

        created = admin is None
        if admin is None:
            admin = AdminUser(
                email=identifier.value,
                phone=phone_value,
                password_hash=hasher.hash(password),
                is_active=True,
            )
            session.add(admin)
        else:
            if create_only:
                raise SystemExit(
                    f"Admin {identifier.value!r} already exists (--create-only)."
                )
            if phone_value is not None:
                admin.phone = phone_value
            admin.password_hash = hasher.hash(password)
            admin.is_active = True

        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            raise SystemExit(
                "Could not save the admin account: the email or phone is "
                "already used by a different row."
            ) from exc

        session.refresh(admin)

    return admin, created


def ensure_admin_seeded() -> None:
    """Create the configured admin on startup if it is missing.

    Safe to call on every boot: an existing account (and its password) is left
    untouched, and nothing happens unless both ``ADMIN_SEED_EMAIL`` and
    ``ADMIN_SEED_PASSWORD`` are configured.
    """
    settings = get_settings()
    email = settings.admin_seed_email
    password = settings.admin_seed_password
    if not email or not password:
        logger.debug(
            "Admin seed skipped: ADMIN_SEED_EMAIL/ADMIN_SEED_PASSWORD not set."
        )
        return

    try:
        identifier = normalise_identifier(email)
    except InvalidIdentifier as exc:
        logger.warning("Admin seed skipped: invalid ADMIN_SEED_EMAIL (%s).", exc.message)
        return

    try:
        with session_scope() as session:
            exists = session.execute(
                select(AdminUser.id).where(AdminUser.email == identifier.value)
            ).scalar_one_or_none()

        if exists is not None:
            logger.debug("Admin seed skipped: %s already exists.", identifier.value)
            return

        admin, _ = seed_admin(
            email=email,
            phone=settings.admin_seed_phone or None,
            password=password,
            create_only=True,
        )
        logger.info("Seeded admin id=%s email=%s", admin.id, admin.email)
    except SQLAlchemyError:
        logger.warning(
            "Admin seed skipped: admin_users is not queryable yet; "
            "run `alembic upgrade head`."
        )
    except SystemExit as exc:
        logger.warning("Admin seed skipped: %s", exc.code)


def main(argv: Sequence[str] | None = None) -> int:
    args = _parse_args(argv)
    if not args.email:
        raise SystemExit(
            "No email given: pass --email or set ADMIN_SEED_EMAIL in .env."
        )
    password = _resolve_password(args.password)

    admin, created = seed_admin(
        email=args.email,
        phone=args.phone,
        password=password,
        create_only=args.create_only,
    )

    action = "Created" if created else "Updated"
    print(f"{action} admin id={admin.id} email={admin.email} phone={admin.phone}")
    print("Password stored as an Argon2id hash; the plaintext was not persisted.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
