import base64
import binascii
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.admin import (
    AdminAuditEvent,
    AdminSetting,
    ProviderVerification,
    SupportCase,
    SupportCaseMessage,
)
from app.models.customer import Bid, Job
from app.models.profile import CustomerProfile, ProviderProfile
from app.models.service_category import ServiceCategory
from app.models.user import User


def _error(status: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status, detail={"code": code, "message": message})


def _stamp(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _audit(
    db: Session,
    actor: User,
    request,
    action: str,
    resource: str,
    resource_id: str,
    before: dict | None = None,
    after: dict | None = None,
    reason: str | None = None,
) -> None:
    db.add(
        AdminAuditEvent(
            actor_id=actor.id,
            action=action,
            resource_type=resource,
            resource_id=resource_id,
            before_data=before,
            after_data=after,
            reason=reason,
            ip_address=request.client.host if request.client else None,
            created_at=datetime.now(UTC),
        )
    )


def _page(db: Session, query, *, limit: int, cursor: str | None):
    try:
        decoded = (
            base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4)).decode()
            if cursor
            else "0"
        )
        offset = int(decoded)
        if offset < 0:
            raise ValueError
    except (ValueError, binascii.Error, UnicodeDecodeError) as exc:
        raise _error(
            422, "CURSOR_INVALID", "The pagination cursor is invalid."
        ) from exc
    rows = db.execute(query.offset(offset).limit(limit + 1)).all()
    if rows and len(rows[0]) == 1:
        rows = [row[0] for row in rows]
    more = len(rows) > limit
    items = rows[:limit]
    return items, (
        base64.urlsafe_b64encode(str(offset + limit).encode()).decode().rstrip("=")
        if more
        else None
    )


def _account_payload(user: User, profile, jobs: int) -> dict:
    name = profile.display_name if profile else ""
    return {
        "id": str(user.id),
        "name": name,
        "displayName": name,
        "email": user.email,
        "phone": user.phone,
        "joinedAt": _stamp(user.created_at),
        "isActive": user.is_active,
        "account": "Active" if user.is_active else "Suspended",
        "emailVerified": user.email_verified_at is not None,
        "jobs": jobs,
        "location": (
            ", ".join(
                filter(
                    None,
                    [
                        getattr(profile, "default_city", None)
                        or getattr(profile, "service_area_city", None),
                        getattr(profile, "default_state", None)
                        or getattr(profile, "service_area_state", None),
                    ],
                )
            )
            if profile
            else ""
        ),
    }


def list_accounts(
    db: Session,
    role: str,
    *,
    search: str | None,
    status: str | None,
    verification: str | None,
    limit: int,
    cursor: str | None,
):
    profile_model = CustomerProfile if role == "customer" else ProviderProfile
    statement = (
        select(User, profile_model)
        .outerjoin(profile_model, profile_model.user_id == User.id)
        .where(User.role == role)
    )
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                User.email.ilike(term),
                User.phone.ilike(term),
                profile_model.display_name.ilike(term),
            )
        )
    if status:
        normalized_status = status.strip().lower()
        if normalized_status not in {
            "active",
            "suspended",
            "inactive",
            "true",
            "false",
            "enabled",
            "disabled",
        }:
            raise _error(422, "ACCOUNT_STATUS_INVALID", "Choose active or suspended.")
        active = normalized_status in {"active", "true", "enabled"}
        statement = statement.where(User.is_active.is_(active))
    if role == "provider" and verification:
        statement = statement.outerjoin(
            ProviderVerification, ProviderVerification.provider_id == User.id
        ).where(
            func.coalesce(ProviderVerification.status, "PENDING_REVIEW")
            == verification.upper()
        )
    statement = statement.order_by(User.created_at.desc(), User.id.desc())
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows, next_cursor = _page(db, statement, limit=limit, cursor=cursor)
    items = []
    for user, profile in rows:
        count = (
            db.scalar(
                select(func.count(Job.id)).where(
                    or_(Job.customer_id == user.id, Job.accepted_provider_id == user.id)
                )
            )
            or 0
        )
        item = _account_payload(user, profile, count)
        if role == "provider":
            verification = db.get(ProviderVerification, user.id)
            item["verification"] = (
                verification.status if verification else "PENDING_REVIEW"
            )
            item["category"] = (
                profile.primary_category.name
                if profile and profile.primary_category
                else None
            )
            item["business"] = profile.headline if profile else None
        items.append(item)
    return {"items": items, "total": total, "nextCursor": next_cursor}


def get_account(db: Session, role: str, account_id: uuid.UUID) -> dict:
    profile_model = CustomerProfile if role == "customer" else ProviderProfile
    result = db.execute(
        select(User, profile_model)
        .outerjoin(profile_model, profile_model.user_id == User.id)
        .where(User.id == account_id, User.role == role)
    ).first()
    if not result:
        raise _error(404, "ACCOUNT_NOT_FOUND", "Account was not found.")
    user, profile = result
    payload = _account_payload(
        user,
        profile,
        db.scalar(
            select(func.count(Job.id)).where(
                or_(Job.customer_id == user.id, Job.accepted_provider_id == user.id)
            )
        )
        or 0,
    )
    if role == "provider":
        verification = db.get(ProviderVerification, user.id)
        payload.update(
            {
                "headline": profile.headline,
                "bio": profile.bio,
                "serviceAreaCity": profile.service_area_city,
                "serviceAreaState": profile.service_area_state,
                "verification": verification.status
                if verification
                else "PENDING_REVIEW",
                "verificationReason": verification.decision_reason
                if verification
                else None,
                "category": profile.primary_category.name
                if profile.primary_category
                else None,
            }
        )
    else:
        payload.update(
            {"defaultCity": profile.default_city, "defaultState": profile.default_state}
        )
    return payload


def update_account(
    db: Session, actor: User, target_id: uuid.UUID, role: str, changes: dict, request
) -> dict:
    target = db.scalar(
        select(User).where(User.id == target_id, User.role == role).with_for_update()
    )
    if not target:
        raise _error(404, "ACCOUNT_NOT_FOUND", "Account was not found.")
    if target.id == actor.id:
        raise _error(
            409, "SELF_SUSPENSION_BLOCKED", "You cannot suspend your own admin session."
        )
    if changes.get("is_active") is None:
        raise _error(
            422, "ACCOUNT_CHANGE_REQUIRED", "Provide an account status change."
        )
    before = {"isActive": target.is_active}
    target.is_active = changes["is_active"]
    after = {"isActive": target.is_active}
    _audit(
        db,
        actor,
        request,
        f"{role.upper()}_ACCOUNT_STATUS_CHANGED",
        role,
        str(target.id),
        before,
        after,
        changes["reason"],
    )
    db.commit()
    return get_account(db, role, target.id)


def list_verifications(
    db: Session,
    *,
    search: str | None,
    status: str | None,
    limit: int,
    cursor: str | None,
):
    statement = (
        select(ProviderProfile, User, ProviderVerification)
        .join(User, User.id == ProviderProfile.user_id)
        .outerjoin(
            ProviderVerification,
            ProviderVerification.provider_id == ProviderProfile.user_id,
        )
        .where(User.role == "provider")
    )
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                ProviderProfile.display_name.ilike(term),
                User.email.ilike(term),
                ProviderProfile.headline.ilike(term),
            )
        )
    if status:
        statement = statement.where(
            func.coalesce(ProviderVerification.status, "PENDING_REVIEW")
            == status.upper()
        )
    statement = statement.order_by(
        ProviderVerification.updated_at.desc().nullslast(),
        ProviderProfile.created_at.desc(),
        ProviderProfile.user_id.desc(),
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows, next_cursor = _page(db, statement, limit=limit, cursor=cursor)
    items = [
        {
            "id": str(p.user_id),
            "providerId": str(p.user_id),
            "provider": p.display_name,
            "business": p.headline,
            "email": user.email,
            "location": ", ".join(
                filter(None, [p.service_area_city, p.service_area_state])
            ),
            "status": verification.status if verification else "PENDING_REVIEW",
            "reason": verification.decision_reason if verification else None,
            "submittedAt": _stamp(
                verification.created_at if verification else p.created_at
            ),
            "reviewedAt": _stamp(verification.reviewed_at) if verification else None,
        }
        for p, user, verification in rows
    ]
    return {"items": items, "total": total, "nextCursor": next_cursor}


def decide_verification(
    db: Session,
    actor: User,
    provider_id: uuid.UUID,
    decision: str,
    reason: str,
    request,
) -> dict:
    profile = db.get(ProviderProfile, provider_id)
    if not profile:
        raise _error(404, "PROVIDER_NOT_FOUND", "Provider was not found.")
    record = db.scalar(
        select(ProviderVerification)
        .where(ProviderVerification.provider_id == provider_id)
        .with_for_update()
    )
    before = {
        "status": record.status if record else "PENDING_REVIEW",
        "reason": record.decision_reason if record else None,
    }
    if not record:
        record = ProviderVerification(provider_id=provider_id)
        db.add(record)
    record.status = decision
    record.decision_reason = reason.strip()
    record.reviewed_by = actor.id
    record.reviewed_at = datetime.now(UTC)
    after = {"status": record.status, "reason": record.decision_reason}
    _audit(
        db,
        actor,
        request,
        "PROVIDER_VERIFICATION_DECIDED",
        "provider_verification",
        str(provider_id),
        before,
        after,
        reason,
    )
    db.commit()
    return {
        "providerId": str(provider_id),
        **after,
        "reviewedAt": _stamp(record.reviewed_at),
    }


def _job_payload(job: Job) -> dict:
    return {
        "id": str(job.id),
        "title": job.title,
        "description": job.description,
        "status": job.status,
        "urgency": job.urgency,
        "customerId": str(job.customer_id),
        "providerId": str(job.accepted_provider_id)
        if job.accepted_provider_id
        else None,
        "category": job.category.name if job.category else None,
        "location": job.service_location,
        "budgetKobo": job.budget_kobo,
        "agreedPriceKobo": job.agreed_price_kobo,
        "createdAt": _stamp(job.created_at),
        "updatedAt": _stamp(job.updated_at),
    }


def list_jobs(
    db: Session,
    *,
    search: str | None,
    status: str | None,
    category_id: uuid.UUID | None,
    limit: int,
    cursor: str | None,
):
    statement = select(Job).options(joinedload(Job.category))
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                Job.title.ilike(term),
                Job.description.ilike(term),
                Job.service_location.ilike(term),
            )
        )
    if status:
        statement = statement.where(Job.status == status.upper())
    if category_id:
        statement = statement.where(Job.category_id == category_id)
    statement = statement.order_by(Job.created_at.desc(), Job.id.desc())
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows, next_cursor = _page(db, statement, limit=limit, cursor=cursor)
    return {
        "items": [_job_payload(job) for job in rows],
        "total": total,
        "nextCursor": next_cursor,
    }


def get_job(db: Session, job_id: uuid.UUID) -> dict:
    job = db.scalar(
        select(Job).options(joinedload(Job.category)).where(Job.id == job_id)
    )
    if not job:
        raise _error(404, "JOB_NOT_FOUND", "Job was not found.")
    payload = _job_payload(job)
    customer = db.get(User, job.customer_id)
    provider = (
        db.get(User, job.accepted_provider_id) if job.accepted_provider_id else None
    )
    payload["customer"] = (
        {
            "id": str(customer.id),
            "name": customer.customer_profile.display_name,
            "email": customer.email,
            "phone": customer.phone,
        }
        if customer
        else None
    )
    payload["provider"] = (
        {
            "id": str(provider.id),
            "name": provider.provider_profile.display_name,
            "email": provider.email,
            "phone": provider.phone,
        }
        if provider and provider.provider_profile
        else None
    )
    return payload


def update_job(
    db: Session, actor: User, job_id: uuid.UUID, reason: str, request
) -> dict:
    job = db.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if not job:
        raise _error(404, "JOB_NOT_FOUND", "Job was not found.")
    if job.status != "AWAITING_BIDS":
        raise _error(
            409,
            "JOB_NOT_CANCELLABLE",
            "Only jobs awaiting bids can be cancelled by an admin.",
        )
    before = {"status": job.status}
    job.status = "CANCELLED"
    db.execute(
        update(Bid)
        .where(Bid.job_id == job.id, Bid.status == "PENDING")
        .values(status="DECLINED")
    )
    after = {"status": job.status}
    _audit(
        db, actor, request, "JOB_CANCELLED", "job", str(job.id), before, after, reason
    )
    db.commit()
    return get_job(db, job.id)


def _case_payload(db: Session, case: SupportCase) -> dict:
    customer = db.get(User, case.customer_id) if case.customer_id else None
    provider = db.get(User, case.provider_id) if case.provider_id else None
    return {
        "id": str(case.id),
        "type": case.case_type.title(),
        "subject": case.subject,
        "summary": case.summary,
        "category": case.category,
        "status": case.status,
        "priority": case.priority,
        "jobId": str(case.job_id) if case.job_id else None,
        "customerId": str(case.customer_id) if case.customer_id else None,
        "customer": customer.customer_profile.display_name
        if customer and customer.customer_profile
        else None,
        "providerId": str(case.provider_id) if case.provider_id else None,
        "provider": provider.provider_profile.display_name
        if provider and provider.provider_profile
        else None,
        "assignedTo": str(case.assigned_admin_id)
        if case.assigned_admin_id
        else "Unassigned",
        "createdAt": _stamp(case.created_at),
        "updatedAt": _stamp(case.updated_at),
        "messages": [
            {
                "id": str(m.id),
                "sender": m.sender_label,
                "body": m.body,
                "createdAt": _stamp(m.created_at),
            }
            for m in case.messages
        ],
    }


def list_cases(
    db: Session,
    case_type: str,
    *,
    search: str | None,
    status: str | None,
    priority: str | None,
    limit: int,
    cursor: str | None,
):
    statement = select(SupportCase).where(SupportCase.case_type == case_type)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                SupportCase.subject.ilike(term),
                SupportCase.summary.ilike(term),
                SupportCase.category.ilike(term),
            )
        )
    if status:
        statement = statement.where(SupportCase.status == status.upper())
    if priority:
        statement = statement.where(SupportCase.priority == priority.upper())
    statement = statement.order_by(SupportCase.created_at.desc(), SupportCase.id.desc())
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows, next_cursor = _page(db, statement, limit=limit, cursor=cursor)
    return {
        "items": [_case_payload(db, item) for item in rows],
        "total": total,
        "nextCursor": next_cursor,
    }


def get_case(db: Session, case_id: uuid.UUID, case_type: str) -> dict:
    case = db.scalar(
        select(SupportCase)
        .options(joinedload(SupportCase.messages))
        .where(SupportCase.id == case_id, SupportCase.case_type == case_type)
    )
    if not case:
        raise _error(404, "CASE_NOT_FOUND", "Case was not found.")
    return _case_payload(db, case)


def update_case(
    db: Session, actor: User, case_id: uuid.UUID, case_type: str, changes: dict, request
) -> dict:
    case = db.scalar(
        select(SupportCase)
        .where(SupportCase.id == case_id, SupportCase.case_type == case_type)
        .with_for_update()
    )
    if not case:
        raise _error(404, "CASE_NOT_FOUND", "Case was not found.")
    before = {
        "status": case.status,
        "priority": case.priority,
        "assignedAdminId": str(case.assigned_admin_id)
        if case.assigned_admin_id
        else None,
    }
    for field in ("status", "priority"):
        if changes.get(field):
            setattr(case, field, changes[field])
    if changes.get("assigned_to_me") is not None:
        case.assigned_admin_id = actor.id if changes["assigned_to_me"] else None
    after = {
        "status": case.status,
        "priority": case.priority,
        "assignedAdminId": str(case.assigned_admin_id)
        if case.assigned_admin_id
        else None,
    }
    _audit(
        db,
        actor,
        request,
        "CASE_UPDATED",
        case_type.lower(),
        str(case.id),
        before,
        after,
        changes["reason"],
    )
    db.commit()
    return get_case(db, case.id, case_type)


def reply_case(
    db: Session, actor: User, case_id: uuid.UUID, message: str, request
) -> dict:
    case = db.scalar(
        select(SupportCase).where(SupportCase.id == case_id).with_for_update()
    )
    if not case:
        raise _error(404, "CASE_NOT_FOUND", "Support case was not found.")
    reply = SupportCaseMessage(
        case_id=case.id, author_id=actor.id, sender_label="Admin", body=message.strip()
    )
    db.add(reply)
    case.assigned_admin_id = actor.id
    _audit(
        db,
        actor,
        request,
        "SUPPORT_REPLY_ADDED",
        "support_case",
        str(case.id),
        None,
        {"messageId": str(reply.id), "body": message.strip()},
    )
    db.commit()
    db.refresh(reply)
    return {
        "id": str(reply.id),
        "caseId": str(case.id),
        "sender": "Admin",
        "body": reply.body,
        "createdAt": _stamp(reply.created_at),
    }


def list_categories(
    db: Session,
    *,
    search: str | None,
    active: bool | None,
    limit: int,
    cursor: str | None,
):
    statement = select(ServiceCategory)
    if search:
        term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                ServiceCategory.name.ilike(term),
                ServiceCategory.description.ilike(term),
            )
        )
    if active is not None:
        statement = statement.where(ServiceCategory.is_active.is_(active))
    statement = statement.order_by(
        ServiceCategory.sort_order, ServiceCategory.name, ServiceCategory.id
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows, next_cursor = _page(db, statement, limit=limit, cursor=cursor)
    return {
        "items": [
            {
                "id": str(item.id),
                "slug": item.slug,
                "name": item.name,
                "description": item.description,
                "parentId": str(item.parent_id) if item.parent_id else None,
                "sortOrder": item.sort_order,
                "isActive": item.is_active,
                "serviceCount": len(item.services),
            }
            for item in rows
        ],
        "total": total,
        "nextCursor": next_cursor,
    }


def create_category(db: Session, actor: User, payload: dict, request) -> dict:
    parent_id = payload.get("parent_id")
    if parent_id and not db.get(ServiceCategory, parent_id):
        raise _error(422, "PARENT_CATEGORY_INVALID", "Parent category was not found.")
    category = ServiceCategory(
        name=payload["name"].strip(),
        slug=payload["slug"].lower(),
        description=payload.get("description"),
        parent_id=parent_id,
        sort_order=payload.get("sort_order", 0),
        is_active=True,
    )
    db.add(category)
    try:
        db.flush()
        _audit(
            db,
            actor,
            request,
            "CATEGORY_CREATED",
            "category",
            str(category.id),
            None,
            {"name": category.name, "slug": category.slug},
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _error(
            409, "CATEGORY_CONFLICT", "A category with this slug already exists."
        ) from exc
    db.refresh(category)
    return {
        "id": str(category.id),
        "name": category.name,
        "slug": category.slug,
        "description": category.description,
        "parentId": str(category.parent_id) if category.parent_id else None,
        "sortOrder": category.sort_order,
        "isActive": category.is_active,
    }


def update_category(
    db: Session, actor: User, category_id: uuid.UUID, changes: dict, request
) -> dict:
    category = db.scalar(
        select(ServiceCategory)
        .where(ServiceCategory.id == category_id)
        .with_for_update()
    )
    if not category:
        raise _error(404, "CATEGORY_NOT_FOUND", "Category was not found.")
    before = {
        "name": category.name,
        "slug": category.slug,
        "isActive": category.is_active,
    }
    for key, field in (
        ("name", "name"),
        ("slug", "slug"),
        ("description", "description"),
        ("sort_order", "sort_order"),
        ("is_active", "is_active"),
    ):
        if key in changes:
            value = changes[key]
            if key == "slug" and value:
                value = value.lower()
            if key == "name" and value:
                value = value.strip()
            setattr(category, field, value)
    if "parent_id" in changes:
        parent_id = changes["parent_id"]
        if parent_id == category.id:
            raise _error(
                422, "CATEGORY_PARENT_INVALID", "A category cannot be its own parent."
            )
        if parent_id and not db.get(ServiceCategory, parent_id):
            raise _error(
                422, "CATEGORY_PARENT_INVALID", "Parent category was not found."
            )
        ancestor = db.get(ServiceCategory, parent_id) if parent_id else None
        while ancestor:
            if ancestor.id == category.id:
                raise _error(
                    422,
                    "CATEGORY_PARENT_INVALID",
                    "Category hierarchy cannot contain a cycle.",
                )
            ancestor = (
                db.get(ServiceCategory, ancestor.parent_id)
                if ancestor.parent_id
                else None
            )
        category.parent_id = parent_id
    after = {
        "name": category.name,
        "slug": category.slug,
        "isActive": category.is_active,
    }
    _audit(
        db,
        actor,
        request,
        "CATEGORY_UPDATED",
        "category",
        str(category.id),
        before,
        after,
    )
    try:
        db.commit()
    except Exception as exc:
        db.rollback()
        raise _error(
            409, "CATEGORY_CONFLICT", "The category conflicts with an existing record."
        ) from exc
    db.refresh(category)
    return {
        "id": str(category.id),
        "name": category.name,
        "slug": category.slug,
        "description": category.description,
        "parentId": str(category.parent_id) if category.parent_id else None,
        "sortOrder": category.sort_order,
        "isActive": category.is_active,
    }


def deactivate_category(
    db: Session, actor: User, category_id: uuid.UUID, request
) -> dict:
    category = db.scalar(
        select(ServiceCategory)
        .where(ServiceCategory.id == category_id)
        .with_for_update()
    )
    if not category:
        raise _error(404, "CATEGORY_NOT_FOUND", "Category was not found.")
    before = {"isActive": category.is_active}
    category.is_active = False
    _audit(
        db,
        actor,
        request,
        "CATEGORY_DEACTIVATED",
        "category",
        str(category.id),
        before,
        {"isActive": False},
        "Category deactivated through admin controls.",
    )
    db.commit()
    return {"id": str(category.id), "isActive": False}


def get_settings(db: Session) -> dict:
    record = db.get(AdminSetting, "platform")
    return {"settings": record.value if record else {}}


def update_settings(db: Session, actor: User, value: dict, request) -> dict:
    record = db.get(AdminSetting, "platform")
    before = record.value if record else {}
    if not record:
        record = AdminSetting(key="platform", value=value, updated_by=actor.id)
        db.add(record)
    else:
        record.value = value
        record.updated_by = actor.id
    _audit(
        db,
        actor,
        request,
        "PLATFORM_SETTINGS_UPDATED",
        "settings",
        "platform",
        before,
        value,
    )
    db.commit()
    return {"settings": record.value, "updatedAt": _stamp(record.updated_at)}


def dashboard(db: Session) -> dict:
    customers = (
        db.scalar(select(func.count(User.id)).where(User.role == "customer")) or 0
    )
    providers = (
        db.scalar(select(func.count(User.id)).where(User.role == "provider")) or 0
    )
    active_customers = (
        db.scalar(
            select(func.count(User.id)).where(
                User.role == "customer", User.is_active.is_(True)
            )
        )
        or 0
    )
    active_providers = (
        db.scalar(
            select(func.count(User.id)).where(
                User.role == "provider", User.is_active.is_(True)
            )
        )
        or 0
    )
    jobs = db.scalar(select(func.count(Job.id))) or 0
    pending_verifications = (
        db.scalar(
            select(func.count(ProviderProfile.user_id))
            .outerjoin(
                ProviderVerification,
                ProviderVerification.provider_id == ProviderProfile.user_id,
            )
            .where(
                func.coalesce(ProviderVerification.status, "PENDING_REVIEW").in_(
                    ["PENDING_REVIEW", "NEEDS_INFORMATION"]
                )
            )
        )
        or 0
    )
    open_cases = (
        db.scalar(
            select(func.count(SupportCase.id)).where(
                SupportCase.status.in_(
                    ["OPEN", "UNDER_REVIEW", "WAITING_CUSTOMER", "WAITING_PROVIDER"]
                )
            )
        )
        or 0
    )
    statuses = {
        status: db.scalar(select(func.count(Job.id)).where(Job.status == status)) or 0
        for status in ["AWAITING_BIDS", "IN_PROGRESS", "COMPLETED", "CANCELLED"]
    }
    return {
        "customers": customers,
        "providers": providers,
        "activeCustomers": active_customers,
        "activeProviders": active_providers,
        "jobs": jobs,
        "pendingVerifications": pending_verifications,
        "openCases": open_cases,
        "jobStatuses": statuses,
        "activeCategories": db.scalar(
            select(func.count(ServiceCategory.id)).where(
                ServiceCategory.is_active.is_(True)
            )
        )
        or 0,
    }


def analytics(db: Session, days: int) -> dict:
    start = datetime.now(UTC) - timedelta(days=days)
    jobs = list(
        db.scalars(select(Job).where(Job.created_at >= start).order_by(Job.created_at))
    )
    by_day: dict[str, int] = {}
    by_status: dict[str, int] = {}
    by_category: dict[str, int] = {}
    for job in jobs:
        day = job.created_at.date().isoformat()
        by_day[day] = by_day.get(day, 0) + 1
        by_status[job.status] = by_status.get(job.status, 0) + 1
        category = job.category.name if job.category else "Uncategorised"
        by_category[category] = by_category.get(category, 0) + 1
    customers = (
        db.scalar(
            select(func.count(User.id)).where(
                User.role == "customer", User.created_at >= start
            )
        )
        or 0
    )
    providers = (
        db.scalar(
            select(func.count(User.id)).where(
                User.role == "provider", User.created_at >= start
            )
        )
        or 0
    )
    return {
        "periodDays": days,
        "from": start.isoformat(),
        "to": datetime.now(UTC).isoformat(),
        "jobCount": len(jobs),
        "registrations": {"customers": customers, "providers": providers},
        "jobActivity": [
            {"date": key, "count": value} for key, value in sorted(by_day.items())
        ],
        "jobStatusDistribution": [
            {"status": key, "count": value} for key, value in sorted(by_status.items())
        ],
        "topCategories": [
            {"category": key, "count": value}
            for key, value in sorted(
                by_category.items(), key=lambda item: (-item[1], item[0])
            )[:10]
        ],
        "estimatedRequestedBudgetKobo": sum(job.budget_kobo or 0 for job in jobs),
        "budgetMetric": "customer_requested_budget_not_revenue",
    }


def list_audit_events(
    db: Session,
    *,
    resource_type: str | None,
    action: str | None,
    limit: int,
    cursor: str | None,
):
    statement = select(AdminAuditEvent)
    if resource_type:
        statement = statement.where(AdminAuditEvent.resource_type == resource_type)
    if action:
        statement = statement.where(AdminAuditEvent.action == action)
    statement = statement.order_by(
        AdminAuditEvent.created_at.desc(), AdminAuditEvent.id.desc()
    )
    total = db.scalar(select(func.count()).select_from(statement.subquery())) or 0
    rows, next_cursor = _page(db, statement, limit=limit, cursor=cursor)
    return {
        "items": [
            {
                "id": str(item.id),
                "actorId": str(item.actor_id) if item.actor_id else None,
                "action": item.action,
                "resourceType": item.resource_type,
                "resourceId": item.resource_id,
                "before": item.before_data,
                "after": item.after_data,
                "reason": item.reason,
                "ipAddress": item.ip_address,
                "createdAt": _stamp(item.created_at),
            }
            for item in rows
        ],
        "total": total,
        "nextCursor": next_cursor,
    }
