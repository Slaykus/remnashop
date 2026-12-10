from collections import Counter
from enum import Enum
from types import SimpleNamespace

import pytest
from sqlalchemy.dialects import postgresql

from scripts.backfill_referral_milestones import (
    UserMilestoneChange,
    build_report,
    calculate_referral_levels,
    milestone_discount,
)
from src.application.dto import UserDto
from src.application.use_cases.referral.commands.attachment import AttachReferral, AttachReferralDto
from src.application.use_cases.referral.commands.milestone import (
    CheckReferralMilestone,
    CheckReferralMilestoneDto,
)
from src.core.enums import ReferralLevel
from src.infrastructure.database.dao.referral import ReferralDaoImpl
from src.web.endpoints.internal import _attach_attribution


def test_referral_levels_follow_graph_depth_and_cap_at_two() -> None:
    rows = [
        {"id": 3, "referrer_id": 2, "referred_id": 3},
        {"id": 1, "referrer_id": 10, "referred_id": 1},
        {"id": 2, "referrer_id": 1, "referred_id": 2},
        {"id": 4, "referrer_id": 3, "referred_id": 4},
    ]

    assert calculate_referral_levels(rows) == {3: 2, 1: 1, 2: 2, 4: 2}


def test_referral_levels_reject_cycles() -> None:
    rows = [
        {"id": 1, "referrer_id": 2, "referred_id": 1},
        {"id": 2, "referrer_id": 1, "referred_id": 2},
    ]

    with pytest.raises(RuntimeError, match="cycle detected"):
        calculate_referral_levels(rows)


@pytest.mark.parametrize(
    ("count", "expected"),
    [(0, 0), (1, 5), (3, 10), (5, 15), (10, 25)],
)
def test_milestone_discount_thresholds(count: int, expected: int) -> None:
    assert milestone_discount(count) == expected


@pytest.mark.asyncio
async def test_paid_referral_query_requires_completed_real_subscription_payment() -> None:
    class _Session:
        statement = None

        async def scalar(self, statement):
            self.statement = statement
            return 2

    dao = ReferralDaoImpl.__new__(ReferralDaoImpl)
    dao.session = _Session()

    assert await dao.get_paid_direct_referral_count(17) == 2
    compiled = dao.session.statement.compile(dialect=postgresql.dialect())
    sql = str(compiled)

    assert "transactions.status" in sql
    assert "transactions.is_test IS false" in sql
    assert "transactions.is_gift IS false" in sql
    assert "transactions.purchase_type IN" in sql
    assert "transactions.plan_snapshot ->>" in sql
    assert "transactions.pricing ->>" in sql
    assert "is_trial" in compiled.params.values()
    assert "final_amount" in compiled.params.values()


def test_report_contains_changes_and_reward_invariant() -> None:
    report = build_report(
        apply=False,
        referral_count=1,
        depth_counts=Counter({1: 1, 2: 0}),
        level_changes=[(7, 1)],
        user_changes=[UserMilestoneChange(2, 123, "rain", 0, 1, 0, 5)],
        reward_summary={
            "rows": 4,
            "issued": 3,
            "issued_amount": 30,
            "pending": 1,
            "pending_amount": 10,
        },
    )

    assert "DRY RUN" in report
    assert "7: 1" in report
    assert "2 | 123 | rain | 0 | 1 | 0 | 5" in report
    assert "rows=4, issued=3, issued amount=30, pending=1, pending amount=10" in report


@pytest.mark.asyncio
async def test_attach_referral_uses_graph_parent_for_level() -> None:
    referrer = UserDto(id=10, telegram_id=100, name="Referrer")
    referred = UserDto(id=20, telegram_id=200, name="Referred")
    saved = []

    class _AttachUow(_Uow):
        async def __aenter__(self):
            return self

    async def get_settings():
        return SimpleNamespace(referral=SimpleNamespace(enable=True))

    async def find_referrer(_code):
        return referrer

    async def find_by_referred_id(user_id):
        if user_id == referrer.id:
            return SimpleNamespace(referrer=UserDto(id=5, name="Parent"))
        return None

    async def find_user(user_id):
        return referred if user_id == referred.id else None

    async def create_referral(dto):
        saved.append(dto)

    async def publish(_event):
        return None

    use_case = AttachReferral.__new__(AttachReferral)
    use_case.uow = _AttachUow()
    use_case.settings_dao = SimpleNamespace(get=get_settings)
    use_case.user_dao = SimpleNamespace(get_by_referral_code=find_referrer, get_by_id=find_user)
    use_case.referral_dao = SimpleNamespace(
        get_by_referred_id=find_by_referred_id,
        create_referral=create_referral,
    )
    use_case.event_publisher = SimpleNamespace(publish=publish)

    await use_case._execute(UserDto(name="actor"), AttachReferralDto(20, "code"))

    assert len(saved) == 1
    assert saved[0].level == ReferralLevel.SECOND


@pytest.mark.asyncio
async def test_web_attribution_uses_graph_parent_for_level() -> None:
    referrer = UserDto(id=10, telegram_id=100, name="Referrer")
    referred = UserDto(id=20, telegram_id=200, name="Referred")
    saved = []

    async def no_ad_link(_code):
        return None

    async def find_referrer(_code):
        return referrer

    async def find_by_referred_id(user_id):
        if user_id == referrer.id:
            return SimpleNamespace(referrer=UserDto(id=5, name="Parent"))
        return None

    async def create_referral(dto):
        saved.append(dto)

    class _AttributionUow:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def commit(self):
            return None

    await _attach_attribution(
        "ref-code",
        referred,
        referred.telegram_id,
        SimpleNamespace(get_by_code=no_ad_link),
        SimpleNamespace(get_by_referral_code=find_referrer),
        SimpleNamespace(
            get_by_referred_id=find_by_referred_id,
            create_referral=create_referral,
        ),
        _AttributionUow(),
    )

    assert len(saved) == 1
    assert saved[0].level == ReferralLevel.SECOND


class _Uow:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def commit(self):
        return None


@pytest.mark.asyncio
async def test_milestone_recount_preserves_higher_discount_and_is_idempotent() -> None:
    user = UserDto(
        id=42,
        telegram_id=420,
        name="Rain",
        paid_referrals_count=2,
        personal_discount=20,
    )
    updates = []
    events = []

    async def get_by_id(_user_id):
        return user

    async def update(updated_user):
        updates.append((updated_user.paid_referrals_count, updated_user.personal_discount))

    async def get_count(_referrer_id):
        return 3

    async def publish(event):
        events.append(event)

    use_case = CheckReferralMilestone.__new__(CheckReferralMilestone)
    use_case.uow = _Uow()
    use_case.user_dao = SimpleNamespace(get_by_id=get_by_id, update=update)
    use_case.referral_dao = SimpleNamespace(get_paid_direct_referral_count=get_count)
    use_case.event_publisher = SimpleNamespace(publish=publish)
    use_case.config = SimpleNamespace(referral_milestones=SimpleNamespace(enabled=True))

    dto = CheckReferralMilestoneDto(referrer_id=42)
    await use_case._execute(UserDto(name="system"), dto)
    await use_case._execute(UserDto(name="system"), dto)

    assert updates == [(3, 20), (3, 20)]
    assert user.paid_referrals_count == 3
    assert user.personal_discount == 20
    assert events == []


@pytest.mark.asyncio
async def test_milestone_awards_discount_once_when_paid_count_reaches_tier() -> None:
    user = UserDto(id=42, telegram_id=420, name="Rain", paid_referrals_count=2)
    updates = []
    events = []

    async def update(updated_user):
        updates.append((updated_user.paid_referrals_count, updated_user.personal_discount))

    async def publish(event):
        events.append(event)

    use_case = CheckReferralMilestone.__new__(CheckReferralMilestone)
    use_case.uow = _Uow()
    use_case.user_dao = SimpleNamespace(get_by_id=lambda _user_id: _resolved(user), update=update)
    use_case.referral_dao = SimpleNamespace(
        get_paid_direct_referral_count=lambda _referrer_id: _resolved(3)
    )
    use_case.event_publisher = SimpleNamespace(publish=publish)
    use_case.config = SimpleNamespace(referral_milestones=SimpleNamespace(enabled=True))

    dto = CheckReferralMilestoneDto(referrer_id=42)
    await use_case._execute(UserDto(name="system"), dto)
    await use_case._execute(UserDto(name="system"), dto)

    assert updates == [(3, 10), (3, 10)]
    assert user.personal_discount == 10
    assert len(events) == 1


async def _resolved(value):
    return value


class _CapturingSession:
    """Records executed statements and returns canned rows so the DAO builds
    its DTOs. Used to inspect the compiled SQL/bind parameters."""

    def __init__(self):
        self.statements = []
        self._row = {
            "total_referrals": 0,
            "level_1_count": 0,
            "level_2_count": 0,
            "unique_referrers": 0,
            "total_rewards_issued": 0,
            "total_points_issued": 0,
            "total_days_issued": 0,
            "referrals_count": 0,
            "referrer_id": None,
            "telegram_id": None,
            "email": None,
            "username": None,
            "level_1": 0,
            "level_2": 0,
            "reward_points": 0,
            "reward_days": 0,
        }

    async def execute(self, statement):
        self.statements.append(statement)
        return self

    def mappings(self):
        return self

    def one(self):
        return self._row

    def first(self):
        return self._row


@pytest.mark.asyncio
async def test_referral_stats_queries_bind_no_enum_literals() -> None:
    # Regression: binding the ReferralLevel IntEnum into a CASE result has no
    # column type to guide asyncpg, which fails at runtime with
    # "expected str, got ReferralLevel". String enums (ReferralRewardType) are
    # accepted by asyncpg and column comparisons are type-processed, so only
    # non-string enums leaking into bind parameters are the bug.
    dao = ReferralDaoImpl.__new__(ReferralDaoImpl)
    dao.session = _CapturingSession()

    await dao.get_stats()
    await dao.get_user_referral_stats(17)

    assert dao.session.statements, "expected the DAO to execute statements"
    for statement in dao.session.statements:
        compiled = statement.compile(dialect=postgresql.dialect())
        for value in compiled.params.values():
            assert not (isinstance(value, Enum) and not isinstance(value, str)), (
                f"non-string enum literal leaked into bind parameters: {value!r}"
            )
