from typing import cast

from dishka import Provider, Scope, alias, provide, provide_all

from app.modules.referrals.bonus_targets import BonusDaysTargets
from app.modules.referrals.dispatch import (
    AssignReferralRewardsDispatch,
    BonusRenewalDispatch,
    CheckReferralMilestoneDispatch,
)
from app.modules.referrals.milestone_repository import MilestoneRepository
from app.modules.referrals.invitations import ReferralInvitations
from app.modules.referrals.invite_repository import ReferralInviteRepository
from app.modules.referrals.repository import ReferralRepository
from app.modules.referrals.tasks import (
    assign_referral_rewards_task,
    check_referral_milestone_task,
    resume_bonus_renewal_task,
)
from app.modules.referrals.usecases import (
    AdjustUserBonusDaysUseCase,
    AdjustUserPointsUseCase,
    AssignReferralRewardsUseCase,
    AttachInvitedUserUseCase,
    AttachReferralOnRegistrationUseCase,
    CheckReferralMilestoneUseCase,
    CreateOwnReferralInviteUseCase,
    DetachInvitedUserUseCase,
    GetOwnReferralStatsUseCase,
    GetReferralSettingsUseCase,
    GetReferralSummaryUseCase,
    GetUserReferralRevenueUseCase,
    GetUserReferralStatsUseCase,
    IsDeadReferralLinkUseCase,
    ListBonusDaysTargetsUseCase,
    ListInvitedUsersUseCase,
    ListOwnInvitedUsersUseCase,
    ListOwnReferralInvitesUseCase,
    ListReferralsUseCase,
    ListUserReferralRewardsUseCase,
    PreviewAttachInvitedUserUseCase,
    PreviewDetachInvitedUserUseCase,
    PruneReferralInvitesUseCase,
    RedeemBonusDaysUseCase,
    ResetOwnReferralCodeUseCase,
    ResetReferralCodeUseCase,
    ResetReferralSettingsUseCase,
    ResumeBonusRenewalUseCase,
    ReverseReferralRewardsUseCase,
    UpdateReferralSettingsUseCase,
)
from app.modules.subscriptions import ReferrerLookup
from app.modules.users import ReferralCodeRedeemer


class ReferralsProvider(Provider):
    scope = Scope.REQUEST

    referral_repository = provide(ReferralRepository)
    milestone_repository = provide(MilestoneRepository)
    referral_invite_repository = provide(ReferralInviteRepository)
    referral_invitations = provide(ReferralInvitations)
    referral_code_redeemer = alias(source=ReferralInvitations, provides=ReferralCodeRedeemer)
    bonus_days_targets = provide(BonusDaysTargets)
    use_cases = provide_all(
        AdjustUserPointsUseCase,
        AdjustUserBonusDaysUseCase,
        GetReferralSettingsUseCase,
        UpdateReferralSettingsUseCase,
        GetOwnReferralStatsUseCase,
        GetUserReferralStatsUseCase,
        ListReferralsUseCase,
        ListUserReferralRewardsUseCase,
        ListInvitedUsersUseCase,
        ListOwnInvitedUsersUseCase,
        GetReferralSummaryUseCase,
        ResetOwnReferralCodeUseCase,
        ResetReferralCodeUseCase,
        ResetReferralSettingsUseCase,
        AttachReferralOnRegistrationUseCase,
        AssignReferralRewardsUseCase,
        ReverseReferralRewardsUseCase,
        GetUserReferralRevenueUseCase,
        RedeemBonusDaysUseCase,
        ListBonusDaysTargetsUseCase,
        ResumeBonusRenewalUseCase,
        AttachInvitedUserUseCase,
        DetachInvitedUserUseCase,
        PreviewAttachInvitedUserUseCase,
        PreviewDetachInvitedUserUseCase,
        CheckReferralMilestoneUseCase,
        ListOwnReferralInvitesUseCase,
        CreateOwnReferralInviteUseCase,
        PruneReferralInvitesUseCase,
        IsDeadReferralLinkUseCase,
    )
    referrer_lookup = alias(source=ReferralRepository, provides=ReferrerLookup)

    @provide(scope=Scope.APP)
    def bonus_renewal_dispatch(self) -> BonusRenewalDispatch:
        return cast(BonusRenewalDispatch, resume_bonus_renewal_task)

    @provide(scope=Scope.APP)
    def assign_referral_rewards_dispatch(self) -> AssignReferralRewardsDispatch:
        return cast(AssignReferralRewardsDispatch, assign_referral_rewards_task)

    @provide(scope=Scope.APP)
    def check_referral_milestone_dispatch(self) -> CheckReferralMilestoneDispatch:
        return cast(CheckReferralMilestoneDispatch, check_referral_milestone_task)


def get_referrals_providers() -> list[Provider]:
    return [ReferralsProvider()]
