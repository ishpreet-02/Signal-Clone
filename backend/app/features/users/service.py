from sqlalchemy.ext.asyncio import AsyncSession

from app.features.users.models import User
from app.features.users.schemas import ProfileResponse, ProfileUpdate


def is_profile_complete(user: User) -> bool:
    return bool(user.display_name and user.display_name.strip())


def profile_response(user: User) -> ProfileResponse:
    return ProfileResponse(
        id=user.id,
        phone_number=user.phone_number,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        profile_complete=is_profile_complete(user),
        created_at=user.created_at,
        updated_at=user.updated_at,
    )


async def update_profile(
    session: AsyncSession, user: User, update: ProfileUpdate
) -> ProfileResponse:
    for field, value in update.model_dump(exclude_unset=True).items():
        setattr(user, field, value)
    await session.flush()
    result = profile_response(user)
    await session.commit()
    return result
