from typing import Optional

from dishka import FromDishka
from dishka.integrations.fastapi import inject
from fastapi import APIRouter, Depends, Query, Request, status
from pydantic import BaseModel

from app.api.dependencies.public import AuthContext, get_auth_context, get_current_user
from app.api.errors import error_responses
from app.core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE
from app.core.enums import PurchaseChannel, SessionAudience
from app.core.utils.http import resolve_client_ip
from app.modules.subscriptions import SubscriptionRepository
from app.modules.transactions.api.schemas import (
    AddonCheckoutRequest,
    CheckoutQuoteResponse,
    CheckoutResponse,
    CreateCheckoutRequest,
    OwnTransactionListResponse,
    OwnTransactionResponse,
    PaymentMethodListResponse,
    PaymentMethodResponse,
    QuoteCheckoutRequest,
    SavedMethodOfferResponse,
)
from app.modules.transactions.dto import (
    AddonCheckoutDto,
    CreateCheckoutDto,
    ListOwnTransactionsDto,
    ListPaymentMethodsDto,
    QuoteCheckoutDto,
)
from app.modules.transactions.usecases import (
    AddonCheckoutUseCase,
    CreateCheckoutUseCase,
    GetOwnTransactionUseCase,
    JoinPaymentWaitlistUseCase,
    ListCheckoutSavedMethodsUseCase,
    ListOwnTransactionsUseCase,
    ListPaymentMethodsUseCase,
    QuoteCheckoutUseCase,
)
from app.modules.users import UserDto

router = APIRouter(tags=["transactions"])


@router.post(
    "/checkout",
    response_model=CheckoutResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 403, 404, 409, 502),
)
@inject
async def create_checkout(
    request: Request,
    payload: CreateCheckoutRequest,
    use_case: FromDishka[CreateCheckoutUseCase],
    actor: UserDto = Depends(get_current_user),
    auth: AuthContext = Depends(get_auth_context),
) -> CheckoutResponse:
    result = await use_case(
        actor,
        CreateCheckoutDto(
            plan_id=payload.plan_id,
            duration_days=payload.duration_days,
            currency=payload.currency,
            purchase_type=payload.purchase_type,
            channel=PurchaseChannel.CABINET,
            gateway_type=payload.gateway_type,
            payment_method=payload.payment_method,
            in_telegram=auth.telegram_mini_app,
            target_subscription_id=payload.target_subscription_id,
            customer_email=payload.customer_email,
            plan_code=payload.plan_code,
            legal_locale=payload.legal_locale,
            expected_price=payload.expected_price,
            replaces_order_id=payload.replaces_order_id,
            is_gift=payload.is_gift,
            saved_method_id=payload.saved_method_id,
            recurring_consent=payload.recurring_consent,
            recurring_terms_id=payload.recurring_terms_id,
            client_ip=resolve_client_ip(request),
            return_to="cabinet" if auth.audience is SessionAudience.CABINET else "default",
        ),
    )
    return CheckoutResponse.model_validate(result, from_attributes=True)


@router.post(
    "/checkout/addon",
    response_model=CheckoutResponse,
    status_code=status.HTTP_201_CREATED,
    responses=error_responses(400, 403, 404, 502),
)
@inject
async def create_addon_checkout(
    request: Request,
    payload: AddonCheckoutRequest,
    use_case: FromDishka[AddonCheckoutUseCase],
    actor: UserDto = Depends(get_current_user),
    auth: AuthContext = Depends(get_auth_context),
) -> CheckoutResponse:
    result = await use_case(
        actor,
        AddonCheckoutDto(
            addon_id=payload.addon_id,
            target_subscription_id=payload.target_subscription_id,
            gateway_type=payload.gateway_type,
            payment_method=payload.payment_method,
            channel=PurchaseChannel.CABINET,
            client_ip=resolve_client_ip(request),
        ),
    )
    return CheckoutResponse.model_validate(result, from_attributes=True)


class DeviceAddonOfferResponse(BaseModel):
    state: str
    current_limit: int
    new_total: int
    days_left: int
    max_devices: int
    amount_rub: str
    methods: list[dict]


@router.get("/checkout/device-addon-offer", response_model=DeviceAddonOfferResponse)
@inject
async def device_addon_offer(
    subscription_repository: FromDishka[SubscriptionRepository],
    list_payment_methods: FromDishka[ListPaymentMethodsUseCase],
    target_subscription_id: Optional[int] = Query(default=None),
    actor: UserDto = Depends(get_current_user),
) -> DeviceAddonOfferResponse:
    from app.core.utils.time import datetime_now
    from app.modules.subscriptions.device_pricing import MAX_ADDON_DEVICES, one_more_device_price

    subs = await subscription_repository.get_active_by_user(actor.id)
    target = next((s for s in subs if s.id == target_subscription_id), None) if target_subscription_id else (
        next((s for s in subs if not s.is_trial), subs[0] if subs else None)
    )
    if target is None:
        return DeviceAddonOfferResponse(state="NO_SUB", current_limit=0, new_total=0, days_left=0, max_devices=MAX_ADDON_DEVICES, amount_rub="0", methods=[])
    current_limit = target.effective_device_limit
    new_total = current_limit + 1
    days_left = max(0, (target.expire_at - datetime_now()).days)
    amount = one_more_device_price(current_limit, target.plan_snapshot.duration_days, days_left)
    methods = await list_payment_methods(actor, ListPaymentMethodsDto(in_telegram=False))
    state = "OK"
    if current_limit <= 0:
        state = "UNLIMITED"
    elif new_total > MAX_ADDON_DEVICES:
        state = "CEILING"
    elif days_left <= 0 or amount <= 0:
        state = "NOTHING_TO_PAY"
    elif not methods:
        state = "NO_METHODS"
    return DeviceAddonOfferResponse(
        state=state,
        current_limit=current_limit,
        new_total=new_total,
        days_left=days_left,
        max_devices=MAX_ADDON_DEVICES,
        amount_rub=str(amount),
        methods=[
            {"gateway_type": m.gateway_type.value, "gateway_title": m.name, "amount": str(amount), "currency": "RUB"}
            for m in methods
        ],
    )


@router.post(
    "/checkout/quote",
    response_model=CheckoutQuoteResponse,
    responses=error_responses(400, 404),
)
@inject
async def quote_checkout(
    payload: QuoteCheckoutRequest,
    use_case: FromDishka[QuoteCheckoutUseCase],
    actor: UserDto = Depends(get_current_user),
) -> CheckoutQuoteResponse:
    quote = await use_case(
        actor,
        QuoteCheckoutDto(
            plan_id=payload.plan_id,
            duration_days=payload.duration_days,
            currency=payload.currency,
            plan_code=payload.plan_code,
            renew_subscription_id=payload.renew_subscription_id,
            change_subscription_id=payload.change_subscription_id,
            gateway_type=payload.gateway_type,
            payment_method=payload.payment_method,
        ),
    )
    # the payment method's markup is inside the list price and credit, never a line of its own
    return CheckoutQuoteResponse(
        base_price=quote.method_base_price,
        change_credit=quote.method_change_credit,
        change_credit_days=quote.change_credit_days,
        plan_discount_percent=quote.plan_discount_percent,
        discount_percent=quote.discount_percent,
        discount_source=quote.discount_source,
        final_price=quote.final_price,
        currency=payload.currency,
        method_markup_percent=quote.method_markup_percent,
        min_amount_raise=quote.min_amount_raise,
    )


@router.get("/checkout/methods", response_model=PaymentMethodListResponse)
@inject
async def list_checkout_methods(
    use_case: FromDishka[ListPaymentMethodsUseCase],
    saved_methods_use_case: FromDishka[ListCheckoutSavedMethodsUseCase],
    actor: UserDto = Depends(get_current_user),
    auth: AuthContext = Depends(get_auth_context),
    split_methods: bool = False,
) -> PaymentMethodListResponse:
    query = ListPaymentMethodsDto(in_telegram=auth.telegram_mini_app, split_methods=split_methods)
    methods = await use_case(actor, query)
    saved_methods = await saved_methods_use_case(actor, query)
    items = [PaymentMethodResponse.model_validate(m, from_attributes=True) for m in methods]
    return PaymentMethodListResponse(
        items=items,
        total=len(items),
        saved_methods=[
            SavedMethodOfferResponse.model_validate(m, from_attributes=True) for m in saved_methods
        ],
    )


@router.post("/checkout/waitlist", status_code=status.HTTP_204_NO_CONTENT)
@inject
async def join_payment_waitlist(
    use_case: FromDishka[JoinPaymentWaitlistUseCase],
    actor: UserDto = Depends(get_current_user),
) -> None:
    await use_case(actor)


@router.get("/transactions/me", response_model=OwnTransactionListResponse)
@inject
async def list_own_transactions(
    use_case: FromDishka[ListOwnTransactionsUseCase],
    actor: UserDto = Depends(get_current_user),
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
) -> OwnTransactionListResponse:
    orders, total = await use_case(actor, ListOwnTransactionsDto(page=page, page_size=page_size))
    return OwnTransactionListResponse(
        items=[OwnTransactionResponse.from_dto(o, actor.language) for o in orders],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/transactions/me/{transaction_id:int}",
    response_model=OwnTransactionResponse,
    responses=error_responses(404),
)
@inject
async def get_own_transaction(
    transaction_id: int,
    use_case: FromDishka[GetOwnTransactionUseCase],
    actor: UserDto = Depends(get_current_user),
) -> OwnTransactionResponse:
    return OwnTransactionResponse.from_dto(await use_case(actor, transaction_id), actor.language)
