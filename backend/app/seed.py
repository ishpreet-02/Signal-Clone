"""Repeatable, idempotent database seeder for Signal Clone demonstration data.

Run from the ``backend/`` directory after applying Alembic migrations::

    python -m app.seed
"""

from __future__ import annotations

import asyncio
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid5

from sqlalchemy import inspect, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.time import utc_now
from app.database.connection import AsyncSessionLocal, engine
from app.features.contacts.models import Contact
from app.features.conversations.models import Conversation, ConversationMember
from app.features.conversations.service import _direct_key
from app.features.messages.models import Message, MessageReceipt
from app.features.users.models import User

EXPECTED_ALEMBIC_HEAD = "0007_message_attachments"
SEED_NAMESPACE = UUID("6e8c2d84-7b9b-4f86-9f67-37b7240f1901")


class SeedError(RuntimeError):
    """Base error raised when database seeding cannot safely proceed."""


class SeedMigrationError(SeedError):
    """Raised when required Alembic migrations have not been applied."""


class SeedConflictError(SeedError):
    """Raised when existing database records conflict with demo seed identities."""


@dataclass(frozen=True)
class DemoUserSpec:
    key: str
    display_name: str
    phone_number: str
    avatar_url: str
    last_seen_offset_minutes: int
    legacy_avatar_url: str | None = None


@dataclass(frozen=True)
class GroupMemberSpec:
    user_key: str
    role: str
    joined_offset_minutes: int


@dataclass(frozen=True)
class DirectConversationSpec:
    key: str
    user_a: str
    user_b: str
    created_by: str
    status: str | None
    requester: str | None
    blocked_by: str | None
    accepted_offset_minutes: int | None
    created_offset_minutes: int


@dataclass(frozen=True)
class GroupConversationSpec:
    key: str
    name: str
    created_by: str
    avatar_url: str | None
    created_offset_minutes: int
    members: tuple[GroupMemberSpec, ...]


@dataclass(frozen=True)
class MessageSpec:
    slug: str
    conversation_key: str
    sender_key: str
    content: str
    offset_minutes: int
    # Receipt state per eligible recipient: "sent" | "delivered" | "read"
    default_receipt: str = "read"
    recipient_overrides: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class EntityCount:
    inserted: int = 0
    reused: int = 0


@dataclass(frozen=True)
class SeedSummary:
    users: EntityCount
    contacts: EntityCount
    direct_conversations: EntityCount
    group_conversations: EntityCount
    memberships: EntityCount
    messages: EntityCount
    receipts: EntityCount


DEMO_USERS: tuple[DemoUserSpec, ...] = (
    DemoUserSpec(
        "aarav",
        "Aarav Sharma",
        "+12025550101",
        "/avatars/avatar-01.webp",
        -6,
        "/avatars/avatar-01.svg",
    ),
    DemoUserSpec(
        "riya",
        "Riya Kapoor",
        "+12025550102",
        "/avatars/avatar-02.webp",
        -2,
        "/avatars/avatar-02.svg",
    ),
    DemoUserSpec(
        "aditya",
        "Aditya Singh",
        "+12025550103",
        "/avatars/avatar-03.webp",
        -24,
        "/avatars/avatar-03.svg",
    ),
    DemoUserSpec(
        "simran",
        "Simran Kaur",
        "+12025550104",
        "/avatars/avatar-04.webp",
        -45,
        "/avatars/avatar-04.svg",
    ),
    DemoUserSpec(
        "kabir",
        "Kabir Mehta",
        "+12025550105",
        "/avatars/avatar-05.webp",
        -18,
        "/avatars/avatar-05.svg",
    ),
    DemoUserSpec(
        "ananya",
        "Ananya Verma",
        "+12025550106",
        "/avatars/avatar-06.webp",
        -95,
        "/avatars/avatar-06.svg",
    ),
    DemoUserSpec(
        "arjun",
        "Arjun Malhotra",
        "+12025550107",
        "/avatars/avatar-07.webp",
        -140,
        "/avatars/avatar-07.svg",
    ),
    DemoUserSpec(
        "meera",
        "Meera Joshi",
        "+12025550108",
        "/avatars/avatar-08.webp",
        -310,
        "/avatars/avatar-08.svg",
    ),
)

# 24 directional relationships: mutual pairs, one-way contacts, and unsaved pairs.
CONTACT_PAIRS: tuple[tuple[str, str], ...] = (
    ("aarav", "riya"),
    ("aarav", "aditya"),
    ("aarav", "simran"),
    ("aarav", "kabir"),
    ("aarav", "meera"),
    ("riya", "aarav"),
    ("riya", "aditya"),
    ("riya", "simran"),
    ("riya", "kabir"),
    ("riya", "ananya"),
    ("aditya", "aarav"),
    ("aditya", "riya"),
    ("aditya", "kabir"),
    ("simran", "aarav"),
    ("simran", "riya"),
    ("simran", "ananya"),
    ("kabir", "aarav"),
    ("kabir", "riya"),
    ("kabir", "arjun"),
    ("ananya", "riya"),
    ("ananya", "simran"),
    ("arjun", "kabir"),
    ("meera", "aditya"),
    ("simran", "kabir"),
)

DIRECT_CONVERSATIONS: tuple[DirectConversationSpec, ...] = (
    DirectConversationSpec(
        "dc_aarav_riya",
        "aarav",
        "riya",
        "aarav",
        "accepted",
        "aarav",
        None,
        -4200,
        -4260,
    ),
    DirectConversationSpec(
        "dc_aarav_aditya",
        "aarav",
        "aditya",
        "aditya",
        "accepted",
        "aditya",
        None,
        -3500,
        -3540,
    ),
    DirectConversationSpec(
        "dc_aarav_kabir",
        "aarav",
        "kabir",
        "aarav",
        "accepted",
        "aarav",
        None,
        -2800,
        -2850,
    ),
    DirectConversationSpec(
        "dc_riya_simran",
        "riya",
        "simran",
        "riya",
        "accepted",
        "riya",
        None,
        -2100,
        -2140,
    ),
    DirectConversationSpec(
        "dc_aditya_kabir",
        "aditya",
        "kabir",
        "kabir",
        "accepted",
        "kabir",
        None,
        -1500,
        -1560,
    ),
    DirectConversationSpec(
        "dc_simran_ananya",
        "simran",
        "ananya",
        "simran",
        "accepted",
        "simran",
        None,
        -1200,
        -1240,
    ),
    DirectConversationSpec(
        "dc_arjun_aarav",
        "arjun",
        "aarav",
        "arjun",
        "pending",
        "arjun",
        None,
        None,
        -55,
    ),
    DirectConversationSpec(
        "dc_meera_riya",
        "meera",
        "riya",
        "meera",
        "pending",
        "meera",
        None,
        None,
        -90,
    ),
    DirectConversationSpec(
        "dc_meera_kabir",
        "meera",
        "kabir",
        "meera",
        "blocked",
        "meera",
        "kabir",
        None,
        -2600,
    ),
)

GROUP_CONVERSATIONS: tuple[GroupConversationSpec, ...] = (
    GroupConversationSpec(
        key="grp_college_friends",
        name="College Friends",
        created_by="aarav",
        avatar_url="/avatars/avatar-03.svg",
        created_offset_minutes=-5000,
        members=(
            GroupMemberSpec("aarav", "admin", -5000),
            GroupMemberSpec("riya", "member", -5000),
            GroupMemberSpec("aditya", "member", -5000),
            GroupMemberSpec("simran", "member", -5000),
            GroupMemberSpec("kabir", "member", -5000),
        ),
    ),
    GroupConversationSpec(
        key="grp_project_team",
        name="Project Team",
        created_by="riya",
        avatar_url="/avatars/avatar-05.svg",
        created_offset_minutes=-3200,
        members=(
            GroupMemberSpec("riya", "admin", -3200),
            GroupMemberSpec("aarav", "member", -3200),
            GroupMemberSpec("aditya", "member", -3200),
            # Kabir joined after the initial 4 setup messages for history-rule demo.
            GroupMemberSpec("kabir", "member", -1800),
        ),
    ),
    GroupConversationSpec(
        key="grp_weekend_plans",
        name="Weekend Plans",
        created_by="simran",
        avatar_url=None,
        created_offset_minutes=-1900,
        members=(
            GroupMemberSpec("simran", "admin", -1900),
            GroupMemberSpec("aarav", "member", -1900),
            GroupMemberSpec("riya", "member", -1900),
            GroupMemberSpec("ananya", "member", -1900),
        ),
    ),
)


def _client_uuid(slug: str) -> UUID:
    return uuid5(SEED_NAMESPACE, f"signal-clone-seed:msg:{slug}")


def _build_messages() -> tuple[MessageSpec, ...]:
    items: list[MessageSpec] = []

    def add(
        conv: str,
        sender: str,
        offset_minutes: int,
        content: str,
        *,
        default_receipt: str = "read",
        overrides: tuple[tuple[str, str], ...] = (),
    ) -> None:
        slug = f"{conv}:{len(items) + 1:03d}:{sender}"
        items.append(
            MessageSpec(
                slug=slug,
                conversation_key=conv,
                sender_key=sender,
                content=content,
                offset_minutes=offset_minutes,
                default_receipt=default_receipt,
                recipient_overrides=overrides,
            )
        )

    # 1. Aarav <-> Riya (12 messages, mix of read/delivered/sent and 2 unread for Aarav)
    add(
        "dc_aarav_riya",
        "aarav",
        -4180,
        "Hey Riya! Did the API migration notes make sense?",
    )
    add(
        "dc_aarav_riya",
        "riya",
        -4172,
        "Mostly yes — just checking how the direct_key constraint works.",
    )
    add(
        "dc_aarav_riya",
        "aarav",
        -4165,
        "Sorted min:max user IDs so each pair maps to one canonical row.",
    )
    add(
        "dc_aarav_riya",
        "riya",
        -2900,
        "Nice, that makes lookups clean. Coffee before the evening standup?",
    )
    add(
        "dc_aarav_riya",
        "aarav",
        -2890,
        "Sounds good, let's meet near the library around 5:30 PM.",
    )
    add(
        "dc_aarav_riya",
        "riya",
        -1400,
        "I pushed the layout notes for the chat sidebar and composer.",
    )
    add(
        "dc_aarav_riya",
        "aarav",
        -1385,
        "Awesome, testing the sidebar filter and unread badges tonight.",
    )
    add(
        "dc_aarav_riya",
        "riya",
        -360,
        "Quick heads up: Simran wants to finalize the weekend carpool list.",
    )
    add(
        "dc_aarav_riya",
        "aarav",
        -345,
        "Got it, I'll reply in Weekend Plans after wrapping this PR.",
    )
    add(
        "dc_aarav_riya",
        "aarav",
        -28,
        "Just pushed the seed script structure — let me know once you review!",
        default_receipt="delivered",
    )
    add(
        "dc_aarav_riya",
        "riya",
        -12,
        "Looks super clean! Also, can we test receipt sync on two browsers later?",
        default_receipt="delivered",
    )
    add(
        "dc_aarav_riya",
        "riya",
        -5,
        "Ping me when your local backend is running.",
        default_receipt="sent",
    )

    # 2. Aarav <-> Aditya (10 messages, all read)
    add(
        "dc_aarav_aditya",
        "aditya",
        -3490,
        "Hey Aarav, do you have the SQLite busy timeout settings handy?",
    )
    add(
        "dc_aarav_aditya",
        "aarav",
        -3482,
        "Yep, 5000ms busy timeout with WAL enabled and foreign keys ON.",
    )
    add(
        "dc_aarav_aditya",
        "aditya",
        -3470,
        "Perfect, thank you. Checking the Alembic batch migration next.",
    )
    add("dc_aarav_aditya", "aarav", -2400, "How did the database constraint check go?")
    add(
        "dc_aarav_aditya",
        "aditya",
        -2392,
        "Passed without diffs after recreating the foreign keys in batch mode.",
    )
    add(
        "dc_aarav_aditya",
        "aarav",
        -900,
        "Want to grab lunch after the afternoon lecture?",
    )
    add("dc_aarav_aditya", "aditya", -885, "Sure! Meet outside the CS block at 1:15?")
    add("dc_aarav_aditya", "aarav", -880, "Works for me, see you there.")
    add(
        "dc_aarav_aditya",
        "aditya",
        -220,
        "Uploaded the updated architecture notes for Friday's demo.",
    )
    add(
        "dc_aarav_aditya",
        "aarav",
        -210,
        "Reviewed and merged into my checklist, looks solid.",
    )

    # 3. Aarav <-> Kabir (8 messages, 1 unread for Kabir)
    add(
        "dc_aarav_kabir",
        "aarav",
        -2790,
        "Hey Kabir, added you to the study notes folder.",
    )
    add(
        "dc_aarav_kabir",
        "kabir",
        -2775,
        "Thanks! Checking the distributed systems summary now.",
    )
    add(
        "dc_aarav_kabir",
        "aarav",
        -1700,
        "Remember our group sync moved to Thursday evening.",
    )
    add(
        "dc_aarav_kabir",
        "kabir",
        -1690,
        "Noted on my calendar. Should I bring the practice sheets?",
    )
    add(
        "dc_aarav_kabir",
        "aarav",
        -1684,
        "Yes please, especially the concurrency section.",
    )
    add(
        "dc_aarav_kabir",
        "kabir",
        -480,
        "I'm reviewing the Project Team backlog tonight.",
    )
    add(
        "dc_aarav_kabir",
        "aarav",
        -465,
        "Great, drop any questions in the group thread.",
    )
    add(
        "dc_aarav_kabir",
        "aarav",
        -18,
        "By the way, did you finish reviewing the SQLite ER diagram?",
        default_receipt="delivered",
    )

    # 4. Riya <-> Simran (8 messages, all read)
    add(
        "dc_riya_simran",
        "riya",
        -2090,
        "Hey Simran! Love the light theme contrast in the chat header.",
    )
    add(
        "dc_riya_simran",
        "simran",
        -2082,
        "Thanks! Kept spacing tight so the desktop rail stays crisp.",
    )
    add("dc_riya_simran", "riya", -1520, "Are we still on for Sunday morning brunch?")
    add(
        "dc_riya_simran",
        "simran",
        -1510,
        "Yes! Thinking 10:30 AM at Third Wave if Ananya can make it.",
    )
    add(
        "dc_riya_simran",
        "riya",
        -1502,
        "She confirmed earlier! I'll post in Weekend Plans too.",
    )
    add(
        "dc_riya_simran",
        "simran",
        -710,
        "Can you send over the reference icon proportions?",
    )
    add(
        "dc_riya_simran",
        "riya",
        -702,
        "Sent! Let me know if the rail alignment looks balanced on mobile.",
    )
    add(
        "dc_riya_simran",
        "simran",
        -695,
        "Checked on 390px viewport — zero horizontal overflow.",
    )

    # 5. Aditya <-> Kabir (8 messages, 2 unread for Aditya)
    add(
        "dc_aditya_kabir",
        "kabir",
        -1490,
        "Aditya, quick question on idempotent message sends.",
    )
    add(
        "dc_aditya_kabir",
        "aditya",
        -1482,
        "Sure, each client generates a UUID per message before POST.",
    )
    add(
        "dc_aditya_kabir",
        "kabir",
        -1475,
        "Got it, and the unique index handles retries cleanly.",
    )
    add(
        "dc_aditya_kabir",
        "aditya",
        -800,
        "Wait, did you see the WebSocket shutdown fix we added?",
    )
    add(
        "dc_aditya_kabir",
        "kabir",
        -790,
        "Yes! Cancelling typing timers and awaiting connection close solved it.",
    )
    add("dc_aditya_kabir", "aditya", -785, "Sweet, all 21 messaging tests pass now.")
    add(
        "dc_aditya_kabir",
        "kabir",
        -42,
        "Can you verify the receipt counts after reconnect?",
        default_receipt="delivered",
    )
    add(
        "dc_aditya_kabir",
        "kabir",
        -15,
        "Also check whether after_id pagination skips any older batch.",
        default_receipt="sent",
    )

    # 6. Simran <-> Ananya (6 messages, all read)
    add(
        "dc_simran_ananya",
        "simran",
        -1190,
        "Hey Ananya, did you pick up the algorithms workbook?",
    )
    add(
        "dc_simran_ananya",
        "ananya",
        -1180,
        "Yes, grabbed two copies from the bookstore!",
    )
    add(
        "dc_simran_ananya",
        "simran",
        -1172,
        "You're a lifesaver — I'll reimburse you on campus tomorrow.",
    )
    add(
        "dc_simran_ananya",
        "ananya",
        -540,
        "Also, are we carrying snacks for Saturday's hike?",
    )
    add(
        "dc_simran_ananya",
        "simran",
        -532,
        "I'm bringing trail mix and extra water bottles.",
    )
    add("dc_simran_ananya", "ananya", -525, "Awesome, I'll pack fruit and sandwiches.")

    # 7. Arjun -> Aarav (2 messages, pending incoming request to Aarav, unread = 2)
    add(
        "dc_arjun_aarav",
        "arjun",
        -52,
        "Hi Aarav, Kabir shared your number for the system design study group.",
        default_receipt="delivered",
    )
    add(
        "dc_arjun_aarav",
        "arjun",
        -49,
        "Let me know if there's room for one more in this week's mock interview.",
        default_receipt="sent",
    )

    # 8. Meera -> Riya (2 messages, pending incoming request to Riya, unread = 2)
    add(
        "dc_meera_riya",
        "meera",
        -88,
        "Hi Riya! Aditya mentioned you're coordinating the UX walkthrough notes.",
        default_receipt="delivered",
    )
    add(
        "dc_meera_riya",
        "meera",
        -82,
        "Could you share the slide deck link before tomorrow's review?",
        default_receipt="sent",
    )

    # 9. Meera -> Kabir (2 messages, blocked by Kabir; delivered-not-read, 0 unread)
    add(
        "dc_meera_kabir",
        "meera",
        -2590,
        "Hey Kabir, are you free for a promotional webinar this weekend?",
        default_receipt="delivered",
    )
    add(
        "dc_meera_kabir",
        "meera",
        -2585,
        "Sending a second reminder link just in case.",
        default_receipt="delivered",
    )

    # 10. Group: College Friends (18 messages)
    add(
        "grp_college_friends",
        "aarav",
        -4950,
        "Welcome everyone to College Friends! Easier than five separate threads.",
    )
    add(
        "grp_college_friends",
        "riya",
        -4942,
        "Finally all in one place. Who's heading to campus early Monday?",
    )
    add(
        "grp_college_friends",
        "aditya",
        -4935,
        "I'll be there around 9 AM to reserve a table in the quiet wing.",
    )
    add(
        "grp_college_friends",
        "simran",
        -4920,
        "Count me in for 9:15, bringing cold coffee for the study sprint.",
    )
    add(
        "grp_college_friends",
        "kabir",
        -4905,
        "I might run 10 minutes late because of lab check-in.",
    )
    add(
        "grp_college_friends",
        "aarav",
        -3800,
        "Anyone started the database normalization problem set yet?",
    )
    add(
        "grp_college_friends",
        "aditya",
        -3790,
        "Finished parts 1 through 3; part 4 has a tricky composite key.",
    )
    add(
        "grp_college_friends",
        "riya",
        -3775,
        "Let's compare notes on part 4 after today's seminar.",
    )
    add(
        "grp_college_friends",
        "simran",
        -2600,
        "Heads up, the campus cafe closes at 6 PM all week.",
    )
    add(
        "grp_college_friends",
        "kabir",
        -2588,
        "Thanks for saving us a wasted walk later!",
    )
    add(
        "grp_college_friends",
        "aarav",
        -1950,
        "Who wants to catch the 7 PM movie on Friday?",
    )
    add("grp_college_friends", "riya", -1940, "Yes! Count me in if we sit center row.")
    add("grp_college_friends", "simran", -1932, "Works for me too.")
    add(
        "grp_college_friends",
        "aditya",
        -1920,
        "I'll book five tickets once Kabir confirms.",
    )
    add(
        "grp_college_friends",
        "kabir",
        -1910,
        "Confirmed! Send UPI split after booking.",
    )
    add(
        "grp_college_friends",
        "aditya",
        -110,
        "Booking confirmed for Friday 7:15 PM, seats G5-G9.",
        overrides=(("kabir", "delivered"),),
    )
    add(
        "grp_college_friends",
        "riya",
        -22,
        "Reminder: bring student IDs at the counter for the discount!",
        default_receipt="delivered",
        overrides=(("simran", "read"), ("aditya", "read"), ("aarav", "delivered")),
    )
    add(
        "grp_college_friends",
        "kabir",
        -8,
        "Got mine packed already — see you all outside the hall at 6:50!",
        default_receipt="sent",
        overrides=(("riya", "delivered"), ("aditya", "delivered")),
    )

    # 11. Group: Project Team (16 messages; Kabir joined at -1800 after 4 messages)
    add(
        "grp_project_team",
        "riya",
        -3180,
        "Kicked off Project Team for the Signal Clone sprint tracking.",
    )
    add(
        "grp_project_team",
        "aarav",
        -3170,
        "Backend auth, OTP rate limiting, and session cookies are wired up.",
    )
    add(
        "grp_project_team",
        "aditya",
        -3162,
        "Alembic schema 0004 and migration recovery tests are in place.",
    )
    add(
        "grp_project_team",
        "riya",
        -3150,
        "Next milestone: real-time WebSocket tickets and receipt updates.",
    )
    # Kabir joins at -1800 and only sees messages from -1780 onward
    add(
        "grp_project_team",
        "riya",
        -1780,
        "Welcome Kabir! We're reviewing message ordering and unread counters today.",
    )
    add(
        "grp_project_team",
        "kabir",
        -1770,
        "Thanks Riya! Pulling the branch and checking the FastAPI routers now.",
    )
    add(
        "grp_project_team",
        "aarav",
        -1755,
        "Remember single-worker SQLite WAL mode keeps writes serialized cleanly.",
    )
    add(
        "grp_project_team",
        "aditya",
        -1200,
        "Confirmed all 21 messaging pytest cases are passing cleanly.",
    )
    add(
        "grp_project_team",
        "kabir",
        -1188,
        "Nice! Checking how after_id catches missed messages on reconnect.",
    )
    add(
        "grp_project_team",
        "riya",
        -1175,
        "Both before_id and after_id cursors are validated in the router.",
    )
    add(
        "grp_project_team",
        "aarav",
        -640,
        "Finished connecting the Settings modal and Profile edit endpoint.",
    )
    add(
        "grp_project_team",
        "riya",
        -630,
        "Verified PATCH /api/v1/users/me updates both sidebar and chat header.",
    )
    add(
        "grp_project_team",
        "kabir",
        -618,
        "What about Calls, Stories, and Linked Devices?",
    )
    add(
        "grp_project_team",
        "riya",
        -610,
        "All three display clean Coming Soon placeholders with zero fake data.",
    )
    add(
        "grp_project_team",
        "aditya",
        -95,
        "Finalizing documentation, ER diagram, and repeatable DB seed script today.",
        overrides=(("kabir", "delivered"),),
    )
    add(
        "grp_project_team",
        "aarav",
        -35,
        "Ready for multi-browser verification as soon as seeding finishes.",
        default_receipt="delivered",
        overrides=(("aditya", "read"),),
    )

    # 12. Group: Weekend Plans (12 messages, 1 unread for Riya & Ananya)
    add(
        "grp_weekend_plans",
        "simran",
        -1880,
        "Created Weekend Plans so we can lock Saturday's sunrise hike.",
    )
    add(
        "grp_weekend_plans",
        "ananya",
        -1870,
        "Yes! Are we targeting Nandi hills trail or the lakeside loop?",
    )
    add(
        "grp_weekend_plans",
        "riya",
        -1860,
        "Lakeside loop is flatter if we're doing brunch right after.",
    )
    add(
        "grp_weekend_plans",
        "aarav",
        -1850,
        "Agreed, lakeside loop + brunch sounds ideal.",
    )
    add(
        "grp_weekend_plans",
        "simran",
        -960,
        "Departure time vote: 6:15 AM sharp from Indiranagar metro?",
    )
    add(
        "grp_weekend_plans",
        "ananya",
        -950,
        "6:15 AM works, I'll bring hot masala chai in a thermos.",
    )
    add("grp_weekend_plans", "riya", -942, "Already sold on the masala chai!")
    add(
        "grp_weekend_plans",
        "aarav",
        -930,
        "I can drive three people if someone handles the playlist.",
    )
    add(
        "grp_weekend_plans",
        "simran",
        -410,
        "Playlist duty claimed! Sending a collaborative queue tonight.",
    )
    add(
        "grp_weekend_plans",
        "ananya",
        -398,
        "Weather forecast says clear skies and 21C in the morning.",
    )
    add("grp_weekend_plans", "riya", -385, "Perfect hiking weather.")
    add(
        "grp_weekend_plans",
        "aarav",
        -14,
        "Updated the route pin and packing checklist — see everyone Saturday morning!",
        default_receipt="delivered",
        overrides=(("simran", "read"), ("ananya", "sent")),
    )

    return tuple(items)


MESSAGES: tuple[MessageSpec, ...] = _build_messages()


async def _ensure_schema_migrated(session: AsyncSession) -> None:
    connection = await session.connection()

    def _inspect_schema(sync_conn) -> tuple[bool, set[str]]:
        inspector = inspect(sync_conn)
        tables = set(inspector.get_table_names())
        return "alembic_version" in tables, tables

    has_alembic, tables = await connection.run_sync(_inspect_schema)
    required_tables = {
        "users",
        "contacts",
        "conversations",
        "conversation_members",
        "messages",
        "message_receipts",
    }
    if not has_alembic or not required_tables.issubset(tables):
        raise SeedMigrationError(
            "Database schema is not initialized. "
            "Run 'python -m alembic upgrade head' first."
        )

    revision = await session.scalar(
        text("SELECT version_num FROM alembic_version LIMIT 1")
    )
    if revision != EXPECTED_ALEMBIC_HEAD:
        raise SeedMigrationError(
            f"Database revision is {revision!r}; expected {EXPECTED_ALEMBIC_HEAD!r}. "
            "Run 'python -m alembic upgrade head' before seeding."
        )


def _timestamp(base_time: datetime, offset_minutes: int) -> datetime:
    return (base_time + timedelta(minutes=offset_minutes)).replace(microsecond=0)


async def _has_conflicting_user_records(session: AsyncSession, user_id: int) -> bool:
    """Check whether an existing user already participates in social/messaging rows."""
    checks = (
        select(Contact.id)
        .where((Contact.owner_id == user_id) | (Contact.contact_id == user_id))
        .limit(1),
        select(ConversationMember.id)
        .where(ConversationMember.user_id == user_id)
        .limit(1),
        select(Conversation.id)
        .where(
            (Conversation.created_by_id == user_id)
            | (Conversation.message_requester_id == user_id)
            | (Conversation.message_request_blocked_by_id == user_id)
        )
        .limit(1),
        select(Message.id).where(Message.sender_id == user_id).limit(1),
        select(MessageReceipt.id).where(MessageReceipt.user_id == user_id).limit(1),
    )
    for query in checks:
        if await session.scalar(query) is not None:
            return True
    return False


async def _seed_users(
    session: AsyncSession, base_time: datetime
) -> tuple[dict[str, User], EntityCount]:
    existing_users = (
        await session.scalars(
            select(User).where(
                User.phone_number.in_([spec.phone_number for spec in DEMO_USERS])
            )
        )
    ).all()
    by_phone = {user.phone_number: user for user in existing_users}

    users: dict[str, User] = {}
    inserted = 0
    reused = 0
    for spec in DEMO_USERS:
        existing = by_phone.get(spec.phone_number)
        if existing is not None:
            if existing.display_name is None:
                allowed_incomplete = {None, spec.avatar_url}
                if spec.legacy_avatar_url is not None:
                    allowed_incomplete.add(spec.legacy_avatar_url)
                if existing.avatar_url not in allowed_incomplete:
                    raise SeedConflictError(
                        f"Incomplete user for {spec.phone_number} has unexpected "
                        f"avatar {existing.avatar_url!r}; refusing to overwrite."
                    )
                if await _has_conflicting_user_records(session, existing.id):
                    raise SeedConflictError(
                        f"Incomplete user for {spec.phone_number} (id={existing.id}) "
                        "has existing contact or conversation records that conflict "
                        f"with demo account {spec.display_name!r}."
                    )
                existing.display_name = spec.display_name
                existing.avatar_url = spec.avatar_url
                if existing.last_seen_at is None:
                    existing.last_seen_at = _timestamp(
                        base_time, spec.last_seen_offset_minutes
                    )
                existing.updated_at = base_time
                users[spec.key] = existing
                reused += 1
                continue

            if (
                existing.display_name == spec.display_name
                and spec.legacy_avatar_url is not None
                and existing.avatar_url == spec.legacy_avatar_url
            ):
                existing.avatar_url = spec.avatar_url
                existing.updated_at = base_time
            elif (
                existing.display_name != spec.display_name
                or existing.avatar_url != spec.avatar_url
            ):
                raise SeedConflictError(
                    f"Existing user for {spec.phone_number} "
                    f"({existing.display_name!r}) conflicts with demo account "
                    f"{spec.display_name!r}."
                )
            users[spec.key] = existing
            reused += 1
            continue

        created_at = _timestamp(base_time, -6000)
        user = User(
            phone_number=spec.phone_number,
            display_name=spec.display_name,
            avatar_url=spec.avatar_url,
            last_seen_at=_timestamp(base_time, spec.last_seen_offset_minutes),
            created_at=created_at,
            updated_at=created_at,
        )
        session.add(user)
        users[spec.key] = user
        inserted += 1

    await session.flush()
    return users, EntityCount(inserted=inserted, reused=reused)


async def _seed_contacts(
    session: AsyncSession, users: dict[str, User], base_time: datetime
) -> EntityCount:
    user_ids = [user.id for user in users.values()]
    existing_rows = (
        await session.execute(
            select(Contact.owner_id, Contact.contact_id).where(
                Contact.owner_id.in_(user_ids),
                Contact.contact_id.in_(user_ids),
            )
        )
    ).all()
    existing_pairs = {(owner_id, contact_id) for owner_id, contact_id in existing_rows}

    inserted = 0
    reused = 0
    for offset, (owner_key, contact_key) in enumerate(CONTACT_PAIRS):
        owner = users[owner_key]
        contact = users[contact_key]
        if owner.id == contact.id:
            raise SeedConflictError("Demo contact list cannot include self-contacts.")
        pair = (owner.id, contact.id)
        if pair in existing_pairs:
            reused += 1
            continue
        session.add(
            Contact(
                owner_id=owner.id,
                contact_id=contact.id,
                created_at=_timestamp(base_time, -5200 + offset),
            )
        )
        existing_pairs.add(pair)
        inserted += 1

    await session.flush()
    return EntityCount(inserted=inserted, reused=reused)


async def _seed_direct_conversations(
    session: AsyncSession, users: dict[str, User], base_time: datetime
) -> tuple[dict[str, Conversation], EntityCount, int, int]:
    keys = [
        _direct_key(users[spec.user_a].id, users[spec.user_b].id)
        for spec in DIRECT_CONVERSATIONS
    ]
    existing_rows = (
        await session.scalars(
            select(Conversation).where(Conversation.direct_key.in_(keys))
        )
    ).all()
    by_key = {conv.direct_key: conv for conv in existing_rows}

    conversations: dict[str, Conversation] = {}
    conv_inserted = 0
    conv_reused = 0
    mem_inserted = 0
    mem_reused = 0

    for spec in DIRECT_CONVERSATIONS:
        user_a = users[spec.user_a]
        user_b = users[spec.user_b]
        creator = users[spec.created_by]
        requester = users[spec.requester] if spec.requester else None
        blocked_by = users[spec.blocked_by] if spec.blocked_by else None
        direct_key = _direct_key(user_a.id, user_b.id)
        existing = by_key.get(direct_key)

        if existing is not None:
            if existing.type != "direct" or existing.created_by_id != creator.id:
                raise SeedConflictError(
                    f"Existing direct conversation {direct_key} conflicts with demo "
                    f"seed expectation (created_by_id={existing.created_by_id})."
                )
            conversation = existing
            conv_reused += 1
        else:
            created_at = _timestamp(base_time, spec.created_offset_minutes)
            accepted_at = (
                _timestamp(base_time, spec.accepted_offset_minutes)
                if spec.accepted_offset_minutes is not None
                else None
            )
            conversation = Conversation(
                type="direct",
                name=None,
                avatar_url=None,
                direct_key=direct_key,
                message_request_status=spec.status,
                message_requester_id=requester.id if requester else None,
                message_request_blocked_by_id=blocked_by.id if blocked_by else None,
                message_request_accepted_at=accepted_at,
                created_by_id=creator.id,
                created_at=created_at,
                updated_at=created_at,
            )
            session.add(conversation)
            await session.flush()
            conv_inserted += 1

        conversations[spec.key] = conversation

        existing_members = (
            await session.scalars(
                select(ConversationMember).where(
                    ConversationMember.conversation_id == conversation.id
                )
            )
        ).all()
        members_by_uid = {member.user_id: member for member in existing_members}
        for participant in (user_a, user_b):
            member = members_by_uid.get(participant.id)
            if member is not None:
                if member.left_at is not None or member.role != "member":
                    raise SeedConflictError(
                        f"Direct conversation {direct_key} has unexpected member state "
                        f"for user {participant.phone_number}."
                    )
                mem_reused += 1
            else:
                session.add(
                    ConversationMember(
                        conversation_id=conversation.id,
                        user_id=participant.id,
                        role="member",
                        joined_at=_timestamp(base_time, spec.created_offset_minutes),
                    )
                )
                mem_inserted += 1

    await session.flush()
    return (
        conversations,
        EntityCount(inserted=conv_inserted, reused=conv_reused),
        mem_inserted,
        mem_reused,
    )


async def _seed_group_conversations(
    session: AsyncSession, users: dict[str, User], base_time: datetime
) -> tuple[dict[str, Conversation], EntityCount, int, int]:
    group_names = [spec.name for spec in GROUP_CONVERSATIONS]
    existing_groups = (
        await session.scalars(
            select(Conversation).where(
                Conversation.type == "group",
                Conversation.name.in_(group_names),
            )
        )
    ).all()
    by_name: dict[str, list[Conversation]] = {}
    for group in existing_groups:
        if group.name:
            by_name.setdefault(group.name, []).append(group)

    conversations: dict[str, Conversation] = {}
    conv_inserted = 0
    conv_reused = 0
    mem_inserted = 0
    mem_reused = 0

    for spec in GROUP_CONVERSATIONS:
        creator = users[spec.created_by]
        candidates = by_name.get(spec.name, [])
        if len(candidates) > 1:
            raise SeedConflictError(
                f"Multiple groups named {spec.name!r} already exist; aborting seed."
            )
        existing = candidates[0] if candidates else None

        if existing is not None:
            if existing.created_by_id != creator.id:
                raise SeedConflictError(
                    f"Existing group {spec.name!r} belongs to another creator "
                    f"(user_id={existing.created_by_id})."
                )
            conversation = existing
            conv_reused += 1
        else:
            created_at = _timestamp(base_time, spec.created_offset_minutes)
            conversation = Conversation(
                type="group",
                name=spec.name,
                avatar_url=spec.avatar_url,
                direct_key=None,
                created_by_id=creator.id,
                created_at=created_at,
                updated_at=created_at,
            )
            session.add(conversation)
            await session.flush()
            conv_inserted += 1

        conversations[spec.key] = conversation

        existing_members = (
            await session.scalars(
                select(ConversationMember).where(
                    ConversationMember.conversation_id == conversation.id
                )
            )
        ).all()
        members_by_uid = {member.user_id: member for member in existing_members}
        for member_spec in spec.members:
            member_user = users[member_spec.user_key]
            existing_member = members_by_uid.get(member_user.id)
            if existing_member is not None:
                if existing_member.left_at is not None:
                    raise SeedConflictError(
                        f"Demo group {spec.name!r} has left member "
                        f"{member_user.phone_number}; refusing to alter state."
                    )
                mem_reused += 1
            else:
                session.add(
                    ConversationMember(
                        conversation_id=conversation.id,
                        user_id=member_user.id,
                        role=member_spec.role,
                        joined_at=_timestamp(
                            base_time, member_spec.joined_offset_minutes
                        ),
                    )
                )
                mem_inserted += 1

    await session.flush()
    return (
        conversations,
        EntityCount(inserted=conv_inserted, reused=conv_reused),
        mem_inserted,
        mem_reused,
    )


async def _seed_messages_and_receipts(
    session: AsyncSession,
    users: dict[str, User],
    conversations: dict[str, Conversation],
    base_time: datetime,
) -> tuple[EntityCount, EntityCount]:
    seeded_pairs = [
        (users[spec.sender_key].id, _client_uuid(spec.slug)) for spec in MESSAGES
    ]
    sender_ids = {sender_id for sender_id, _ in seeded_pairs}
    client_ids = [client_id for _, client_id in seeded_pairs]

    existing_messages = (
        await session.scalars(
            select(Message).where(
                Message.sender_id.in_(sender_ids),
                Message.client_message_id.in_(client_ids),
            )
        )
    ).all()
    msg_by_key = {
        (msg.sender_id, msg.client_message_id): msg for msg in existing_messages
    }

    conv_ids = [conv.id for conv in conversations.values()]
    all_members = (
        await session.scalars(
            select(ConversationMember).where(
                ConversationMember.conversation_id.in_(conv_ids),
                ConversationMember.left_at.is_(None),
            )
        )
    ).all()
    members_by_conv: dict[int, list[ConversationMember]] = {}
    for member in all_members:
        members_by_conv.setdefault(member.conversation_id, []).append(member)

    user_key_by_id = {user.id: key for key, user in users.items()}

    msg_inserted = 0
    msg_reused = 0
    seeded_msgs: list[tuple[MessageSpec, Message, Conversation]] = []
    latest_by_conv: dict[int, datetime] = {}

    for spec in MESSAGES:
        conv = conversations[spec.conversation_key]
        sender = users[spec.sender_key]
        client_id = _client_uuid(spec.slug)
        msg_time = _timestamp(base_time, spec.offset_minutes)

        existing = msg_by_key.get((sender.id, client_id))
        if existing is not None:
            if existing.conversation_id != conv.id or existing.content != spec.content:
                raise SeedConflictError(
                    f"Existing message ({sender.phone_number}, {client_id}) conflicts "
                    "with seeded content or conversation."
                )
            message = existing
            msg_reused += 1
        else:
            message = Message(
                conversation_id=conv.id,
                sender_id=sender.id,
                client_message_id=client_id,
                content=spec.content,
                created_at=msg_time,
            )
            session.add(message)
            msg_inserted += 1

        seeded_msgs.append((spec, message, conv))
        prev_latest = latest_by_conv.get(conv.id)
        if prev_latest is None or message.created_at > prev_latest:
            latest_by_conv[conv.id] = message.created_at

    await session.flush()

    message_ids = [msg.id for _, msg, _ in seeded_msgs]
    existing_receipts = (
        await session.execute(
            select(MessageReceipt.message_id, MessageReceipt.user_id).where(
                MessageReceipt.message_id.in_(message_ids)
            )
        )
    ).all()
    receipt_pairs = {(mid, uid) for mid, uid in existing_receipts}

    rcpt_inserted = 0
    rcpt_reused = 0

    for spec, message, conv in seeded_msgs:
        overrides = dict(spec.recipient_overrides)
        for member in members_by_conv.get(conv.id, ()):
            if member.user_id == message.sender_id:
                continue
            if conv.type == "group" and member.joined_at > message.created_at:
                continue

            if (message.id, member.user_id) in receipt_pairs:
                rcpt_reused += 1
                continue

            recipient_key = user_key_by_id.get(member.user_id, "")
            state = overrides.get(recipient_key, spec.default_receipt)
            if (
                conv.type == "direct"
                and conv.message_request_status in {"pending", "blocked"}
                and state == "read"
            ):
                state = "delivered"

            delivered_at: datetime | None = None
            read_at: datetime | None = None
            created_at = message.created_at
            if state in {"delivered", "read"}:
                delivered_at = message.created_at + timedelta(seconds=12)
            if state == "read":
                read_at = delivered_at + timedelta(seconds=25)

            session.add(
                MessageReceipt(
                    message_id=message.id,
                    user_id=member.user_id,
                    delivered_at=delivered_at,
                    read_at=read_at,
                    created_at=created_at,
                )
            )
            receipt_pairs.add((message.id, member.user_id))
            rcpt_inserted += 1

    # Sync conversation.updated_at only if new messages advanced latest activity.
    if msg_inserted > 0:
        for conv in conversations.values():
            latest_msg_at = latest_by_conv.get(conv.id)
            if latest_msg_at is not None and latest_msg_at > conv.updated_at:
                conv.updated_at = latest_msg_at

    await session.flush()
    return (
        EntityCount(inserted=msg_inserted, reused=msg_reused),
        EntityCount(inserted=rcpt_inserted, reused=rcpt_reused),
    )


async def seed_database(
    session_factory: async_sessionmaker[AsyncSession] = AsyncSessionLocal,
    *,
    now: datetime | None = None,
) -> SeedSummary:
    """Populate the database with repeatable fictional demo data."""
    base_time = (now or utc_now()).replace(microsecond=0)

    async with session_factory() as session:
        try:
            await _ensure_schema_migrated(session)
            users, user_counts = await _seed_users(session, base_time)
            contact_counts = await _seed_contacts(session, users, base_time)
            (
                direct_convs,
                direct_counts,
                d_mem_in,
                d_mem_re,
            ) = await _seed_direct_conversations(session, users, base_time)
            (
                group_convs,
                group_counts,
                g_mem_in,
                g_mem_re,
            ) = await _seed_group_conversations(session, users, base_time)
            all_conversations = {**direct_convs, **group_convs}
            message_counts, receipt_counts = await _seed_messages_and_receipts(
                session, users, all_conversations, base_time
            )
            await session.commit()
            return SeedSummary(
                users=user_counts,
                contacts=contact_counts,
                direct_conversations=direct_counts,
                group_conversations=group_counts,
                memberships=EntityCount(
                    inserted=d_mem_in + g_mem_in,
                    reused=d_mem_re + g_mem_re,
                ),
                messages=message_counts,
                receipts=receipt_counts,
            )
        except Exception:
            await session.rollback()
            raise


async def _run_cli() -> int:
    settings = get_settings()
    try:
        summary = await seed_database(AsyncSessionLocal)
    except SeedError as error:
        print(f"Seed failed: {error}", file=sys.stderr)
        return 1
    finally:
        await engine.dispose()

    print(f"Signal Clone seed completed ({settings.database_url}):")
    for label, count in (
        ("Users", summary.users),
        ("Contacts", summary.contacts),
        ("Direct conversations", summary.direct_conversations),
        ("Group conversations", summary.group_conversations),
        ("Memberships", summary.memberships),
        ("Messages", summary.messages),
        ("Message receipts", summary.receipts),
    ):
        print(f"  - {label}: {count.inserted} inserted, {count.reused} reused")
    print(f"Demo login OTP: {settings.mock_otp} (example user: +12025550101)")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_run_cli()))
