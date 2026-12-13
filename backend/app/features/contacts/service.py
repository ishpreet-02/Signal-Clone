from datetime import UTC, datetime

from pydantic import ValidationError
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.time import utc_now
from app.features.auth.dependencies import AuthenticationContext
from app.features.auth.models import Session
from app.features.contacts.models import Contact
from app.features.contacts.schemas import (
    ContactResponse,
    ContactUserResponse,
    PhoneNumberQuery,
)
from app.features.users.models import User


class ContactOperationError(Exception):
    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(detail)


def _utc_string(value: datetime) -> str:
    aware = value.replace(tzinfo=UTC) if value.tzinfo is None else value.astimezone(UTC)
    return aware.isoformat().replace("+00:00", "Z")


async def list_contacts(
    session: AsyncSession, owner_id: int, search: str | None
) -> list[ContactResponse]:
    statement = (
        select(Contact, User)
        .join(User, User.id == Contact.contact_id)
        .where(Contact.owner_id == owner_id, User.deleted_at.is_(None))
        .order_by(User.display_name.collate("NOCASE"), User.phone_number, User.id)
    )
    if search and search.strip():
        term = f"%{search.strip()}%"
        statement = statement.where(
            User.display_name.ilike(term) | User.phone_number.ilike(term)
        )
    rows = (await session.execute(statement)).all()
    return [
        ContactResponse(
            id=user.id,
            phone_number=user.phone_number,
            display_name=user.display_name,
            avatar_url=user.avatar_url,
            created_at=contact.created_at,
        )
        for contact, user in rows
    ]


async def find_registered_user(
    session: AsyncSession, phone_number: str, current_user_id: int
) -> ContactUserResponse:
    try:
        query = PhoneNumberQuery(phone_number=phone_number)
    except ValidationError as exc:
        raise ContactOperationError(
            422, "Phone number must use international format."
        ) from exc
    user = await session.scalar(
        select(User).where(
            User.phone_number == query.phone_number,
            User.id != current_user_id,
            User.deleted_at.is_(None),
        )
    )
    if user is None:
        raise ContactOperationError(404, "Registered user not found.")
    return ContactUserResponse(
        id=user.id,
        phone_number=user.phone_number,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
    )


async def _begin_write(session: AsyncSession, auth: AuthenticationContext) -> None:
    # Authentication has already performed reads on this request-scoped session.
    await session.commit()
    await session.execute(text("BEGIN IMMEDIATE"))
    current = await session.scalar(
        select(Session)
        .where(Session.id == auth.session.id)
        .execution_options(populate_existing=True)
    )
    if (
        current is None
        or current.user_id != auth.user.id
        or current.revoked_at is not None
        or current.expires_at <= utc_now()
    ):
        await session.rollback()
        raise ContactOperationError(401, "Unauthorized.")


async def add_contact(
    session: AsyncSession, auth: AuthenticationContext, contact_user_id: int
) -> ContactResponse:
    if contact_user_id == auth.user.id:
        raise ContactOperationError(409, "You cannot add yourself as a contact.")

    await _begin_write(session, auth)
    try:
        target = await session.get(User, contact_user_id)
        if target is None or target.deleted_at is not None:
            raise ContactOperationError(404, "Registered user not found.")
        existing = await session.scalar(
            select(Contact).where(
                Contact.owner_id == auth.user.id,
                Contact.contact_id == contact_user_id,
            )
        )
        if existing is not None:
            raise ContactOperationError(409, "This user is already a contact.")

        contact = Contact(owner_id=auth.user.id, contact_id=contact_user_id)
        session.add(contact)
        await session.flush()
        response = ContactResponse(
            id=target.id,
            phone_number=target.phone_number,
            display_name=target.display_name,
            avatar_url=target.avatar_url,
            created_at=contact.created_at,
        )
        await session.commit()
        return response
    except IntegrityError as exc:
        await session.rollback()
        raise ContactOperationError(409, "This user is already a contact.") from exc
    except Exception:
        await session.rollback()
        raise
