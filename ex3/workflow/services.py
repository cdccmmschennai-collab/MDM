"""
Material change workflow: every status change and every team / TL change goes through this module.

    Save (employee)      -> DRAFT          visible to the author only; the material record is not touched
    Submit (employee)    -> SUBMITTED      goes to the TL of the author's team (team copied at submit)
    Approve (TL / Admin) -> APPROVED       the saved change is written to the material record (same code as a
                                           direct save: library/services/item_master_writer.py)
    Reject (TL / Admin)  -> REJECTED       back to the author with remarks; the author corrects and resubmits
    Withdraw (employee)  -> WITHDRAWN      a draft or rejected request is dropped

Each change locks the request row, checks the move is allowed and writes a WorkflowEvent in one transaction.
"""
import copy

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Case, CharField, Exists, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Concat
from django.utils import timezone
from rest_framework import serializers as drf_serializers

from core.permissions import user_is_admin
from library.models import (
    ItemMaster, ItemMasterManufacturerReference, ItemSource, ManufacturerReferenceDetails,
)

from .models import MaterialChangeRequest as MCR, Team, TeamMembership, WorkflowEvent


class WorkflowError(Exception):
    def __init__(self, message, status=400, code=''):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


# ---------------------------------------------------------------- who is who

def enforced():
    return bool(getattr(settings, 'WORKFLOW_ENFORCED', False))


def led_teams(user):
    if not user or not user.is_authenticated:
        return Team.objects.none()
    return Team.objects.filter(leader=user, is_active=True)


def is_team_leader(user):
    return led_teams(user).exists()


def user_team(user):
    """The employee's active team, or None."""
    m = TeamMembership.objects.select_related('team__leader').filter(user=user, team__is_active=True).first()
    return m.team if m else None


def can_write_master(user):
    """May this user save the material record directly (PUT im-dropdown/)?"""
    return not enforced() or user_is_admin(user) or is_team_leader(user)


def direct_save_refusal(user):
    """Message refusing a direct save, or None when it is allowed (always None while WORKFLOW_ENFORCED is off)."""
    if can_write_master(user):
        return None
    if user_team(user) is None:
        return ('You are not assigned to a team. Ask the Admin to add you to your team (MECH / ELEC / INST) '
                'before editing materials.')
    return ('Material changes need Team Leader approval: use Save Draft, then Submit. '
            'The material record is updated when your Team Leader approves.')


def uses_requests(user):
    """Editor mode: True = Save / Submit go to the workflow; False = saves write the record as before."""
    return not can_write_master(user)


def display_name(user):
    if not user:
        return ''
    return (user.get_full_name() or '').strip() or user.username


# ---------------------------------------------------------------- what each user may see

def visible_requests(user):
    """Requests the user may open: own requests; submitted ones of the teams they lead; everything for admins."""
    qs = MCR.objects.select_related('author', 'team__leader', 'reviewer', 'item_code')
    if user_is_admin(user):
        return qs
    return qs.filter(Q(author=user) | (Q(team__leader=user, team__is_active=True) & ~Q(status=MCR.DRAFT)))


def tl_requests(user):
    """The TL dashboard: requests of the teams the user leads (all teams for admins). Drafts never show."""
    qs = MCR.objects.select_related('author', 'team__leader', 'reviewer', 'item_code').exclude(status=MCR.DRAFT)
    if user_is_admin(user):
        return qs.filter(team__isnull=False)
    return qs.filter(team__leader=user, team__is_active=True)


def can_review(user, req):
    if user_is_admin(user):
        return True
    return bool(req.team and req.team.is_active and req.team.leader_id == user.id)


# ---------------------------------------------------------------- materials and their current status

# in order of precedence: the first one that applies is the material's status
MATERIAL_STATUS = {
    'SUBMITTED': 'Waiting for approval',
    'REJECTED': 'Returned',
    'DRAFT': 'Draft',                 # the user's own only: another user's draft is private and never shown
    'COMPLETED': 'Completed',
    'IN_PROGRESS': 'In progress',
    'NOT_STARTED': 'Not started',
}


def materials(user, search='', part_number='', status=''):
    """
    Every material (ItemSource) with its status (annotation workflow_status).
    search: beginning of the material code, or words that must all be in the description (client's or enriched).
    """
    qs = ItemSource.objects.select_related(
        'uom', 'discipline', 'classification_template__noun', 'classification_template__modifier1',
        'classification_template__modifier2', 'classification_template__modifier3')

    words = (search or '').split()
    if words:
        in_desc = Q()
        for w in words:
            in_desc &= Q(short_desc__icontains=w)
        qs = qs.filter(Q(material_code__startswith=search.strip()) | in_desc
                       | Q(material_code__in=ItemMaster.objects.filter(in_desc).values('item_code_id')))
    part_number = (part_number or '').strip()
    if part_number:
        has_part = Q(manufacturer_part_number__icontains=part_number) | Q(oem_part_number__icontains=part_number)
        qs = qs.filter(
            Q(material_code__in=ManufacturerReferenceDetails.objects.filter(has_part).values('material_number_id'))
            | Q(material_code__in=ItemMasterManufacturerReference.objects.filter(has_part).values('material_number_id')))

    requests = MCR.objects.filter(item_code_id=OuterRef('material_code'))
    enriched = ItemMaster.objects.filter(item_code_id=OuterRef('material_code'))
    qs = qs.annotate(
        enriched_desc=Subquery(enriched.order_by('id').values('short_desc')[:1]),
        workflow_status=Case(
            When(Exists(requests.filter(status=MCR.SUBMITTED)), then=Value('SUBMITTED')),
            When(Exists(requests.filter(status=MCR.REJECTED)), then=Value('REJECTED')),
            When(Exists(requests.filter(status=MCR.DRAFT, author=user)), then=Value('DRAFT')),
            # completion: on the ClassificationValue, or on the ItemMaster when it has none (ItemMasterViewSet)
            When(Exists(enriched.filter(Q(classification__isCompleted=True)
                                        | Q(classification__isnull=True, isCompleted=True))), then=Value('COMPLETED')),
            When(Exists(enriched), then=Value('IN_PROGRESS')),
            default=Value('NOT_STARTED'), output_field=CharField()))
    if status in MATERIAL_STATUS:
        qs = qs.filter(workflow_status=status)
    if words or part_number or status not in ('', 'NOT_STARTED'):
        # Few matches among all materials: sorting on an expression makes PostgreSQL find them first (parallel scan)
        # and then sort, instead of walking the whole material_code index looking for a page of them (0.7s, not 4s)
        return qs.order_by(Concat('material_code', Value('')))
    return qs.order_by('material_code')


# ---------------------------------------------------------------- helpers

def _event(req=None, action='', actor=None, from_status='', to_status='', remarks='', payload=None,
           team=None, subject_user=None):
    return WorkflowEvent.objects.create(
        request=req, team=team or (req.team if req else None), subject_user=subject_user, action=action,
        actor=actor, actor_username=actor.username if actor else '', from_status=from_status,
        to_status=to_status, remarks=remarks or '', payload=payload)


def _master(item_code, template_id):
    return ItemMaster.objects.filter(item_code_id=item_code, template_id=template_id).order_by('id').first()


def _clean_payload(data):
    """The part of a PUT im-dropdown/ body that is kept: enriched_data, enriched_mf_data, isenrichedCompleted."""
    if not isinstance(data, dict):
        raise WorkflowError('Invalid request body.')
    enriched = data.get('enriched_data')
    if not isinstance(enriched, dict):
        raise WorkflowError('enriched_data is required.')
    item_code = str(enriched.get('item_code') or '').strip()
    template_id = enriched.get('template_id')
    try:
        template_id = int(template_id)
    except (TypeError, ValueError):
        raise WorkflowError('enriched_data.template_id is required.')
    if not item_code:
        raise WorkflowError('enriched_data.item_code is required.')
    if not ItemSource.objects.filter(material_code=item_code).exists():
        raise WorkflowError(f'Material Code {item_code} does not exist.')
    mf = data.get('enriched_mf_data') or []
    if not isinstance(mf, list):
        raise WorkflowError('enriched_mf_data must be a list.')
    payload = {
        'enriched_data': copy.deepcopy(enriched),
        'enriched_mf_data': copy.deepcopy(mf),
        'isenrichedCompleted': bool(data.get('isenrichedCompleted')),
    }
    payload['enriched_data']['item_code'] = item_code
    payload['enriched_data']['template_id'] = template_id
    return payload, item_code, template_id


def _locked(req_id):
    try:
        return MCR.objects.select_for_update(of=('self',)).select_related('team').get(pk=req_id)
    except MCR.DoesNotExist:
        raise WorkflowError('Request not found.', status=404)


def _busy_message(other):
    who = display_name(other.author)
    return (f'Material {other.item_code_id} already has an open change request by {who} '
            f'({other.get_status_display()}). It can be edited again once that request is approved or withdrawn.')


# ---------------------------------------------------------------- employee actions

def open_request_for(user, item_code, template_id):
    """(the user's own open request, someone else's open request) for one material; either may be None."""
    req = (MCR.objects.select_related('author', 'team', 'reviewer')
           .filter(item_code_id=item_code, template_id=template_id, status__in=MCR.OPEN).first())
    if req is None:
        return None, None
    return (req, None) if req.author_id == user.id else (None, req)


def save_draft(user, data, submit=False):
    """Save the editor's change as the user's draft (and submit it when submit=True). Returns the request."""
    payload, item_code, template_id = _clean_payload(data)
    with transaction.atomic():
        req = (MCR.objects.select_for_update(of=('self',))
               .filter(item_code_id=item_code, template_id=template_id, status__in=MCR.OPEN).first())
        if req is not None and req.author_id != user.id:
            raise WorkflowError(_busy_message(req), status=409, code='busy')
        if req is not None and req.status == MCR.SUBMITTED:
            raise WorkflowError('This change is already submitted and waiting for Team Leader approval.',
                                status=409, code='submitted')
        if req is None:
            master = _master(item_code, template_id)
            from library.serializers import ItemMasterSerializer
            try:
                with transaction.atomic():
                    req = MCR.objects.create(
                        item_code_id=item_code, template_id=template_id, item_master=master, author=user,
                        payload=payload,
                        base_snapshot=ItemMasterSerializer(master).data if master else None,
                        base_modified=master.modified_date if master else None)
            except IntegrityError:
                # someone else opened a request for the same material at the same moment
                other = MCR.objects.filter(item_code_id=item_code, template_id=template_id,
                                           status__in=MCR.OPEN).first()
                raise WorkflowError(_busy_message(other) if other else 'Please try again.', status=409, code='busy')
            _event(req, WorkflowEvent.SAVED, user, '', MCR.DRAFT)
        else:
            before = req.status
            req.payload = payload
            req.status = MCR.DRAFT
            req.save(update_fields=['payload', 'status', 'updated_at'])
            _event(req, WorkflowEvent.SAVED, user, before, MCR.DRAFT)
        if submit:
            req = _submit_locked(user, req)
    return req


def submit(user, req_id):
    with transaction.atomic():
        return _submit_locked(user, _locked(req_id))


def _submit_locked(user, req):
    if req.author_id != user.id:
        raise WorkflowError('Request not found.', status=404)
    if req.status not in (MCR.DRAFT, MCR.REJECTED):
        raise WorkflowError(f'A {req.get_status_display().lower()} request cannot be submitted.', status=409)
    team = user_team(user)
    if team is None:
        raise WorkflowError('You are not assigned to a team. Ask the Admin to add you to your team.')
    if team.leader_id is None:
        raise WorkflowError(f'Team {team.code} has no Team Leader yet. Ask the Admin to assign one.')
    before = req.status
    req.team = team
    req.status = MCR.SUBMITTED
    req.revision += 1
    req.submitted_at = timezone.now()
    req.reviewer = None
    req.decided_at = None
    req.save(update_fields=['team', 'status', 'revision', 'submitted_at', 'reviewer', 'decided_at', 'updated_at'])
    action = WorkflowEvent.RESUBMITTED if req.revision > 1 else WorkflowEvent.SUBMITTED
    _event(req, action, user, before, MCR.SUBMITTED, payload=req.payload)
    return req


def withdraw(user, req_id):
    with transaction.atomic():
        req = _locked(req_id)
        if req.author_id != user.id:
            raise WorkflowError('Request not found.', status=404)
        if req.status not in (MCR.DRAFT, MCR.REJECTED):
            raise WorkflowError(f'A {req.get_status_display().lower()} request cannot be withdrawn.', status=409)
        before = req.status
        req.status = MCR.WITHDRAWN
        req.save(update_fields=['status', 'updated_at'])
        _event(req, WorkflowEvent.WITHDRAWN, user, before, MCR.WITHDRAWN)
    return req


# ---------------------------------------------------------------- TL actions

def is_stale(req):
    """True when the material record changed after the request was started (another save would be overwritten)."""
    master = _master(req.item_code_id, req.template_id)
    if master is None:
        return req.base_modified is not None          # the record was deleted
    return req.base_modified is None or master.modified_date > req.base_modified


def _check_reviewer(user, req):
    if not can_review(user, req):
        raise WorkflowError('Request not found.', status=404)
    if req.author_id == user.id and not user_is_admin(user):
        raise WorkflowError('You cannot approve or reject your own request.', status=403)
    if req.status != MCR.SUBMITTED:
        by = f' by {display_name(req.reviewer)}' if req.reviewer else ''
        raise WorkflowError(f'This request is already {req.get_status_display().lower()}{by}.', status=409,
                            code='decided')


def approve(user, req_id, remarks='', force=False):
    """Write the change to the material record, then mark the request approved. All or nothing."""
    from library.services.item_master_writer import save_enrichment
    with transaction.atomic():
        req = _locked(req_id)
        _check_reviewer(user, req)
        if is_stale(req) and not force:
            raise WorkflowError('The material record was changed after this request was created. '
                                'Approving will overwrite those changes. Approve anyway, or reject so the '
                                'employee can review the latest data.', status=409, code='stale')
        payload = copy.deepcopy(req.payload)
        enriched = payload['enriched_data']
        master = _master(req.item_code_id, req.template_id)
        enriched['id'] = master.id if master else None      # the record as it is now
        try:
            # saved as the employee's edit (created_by / modified_by = author); the approver is in the history
            data, http_status = save_enrichment(enriched, payload.get('enriched_mf_data') or [],
                                                payload.get('isenrichedCompleted'), req.author_id)
        except drf_serializers.ValidationError as exc:
            raise WorkflowError(f'The change could not be applied: {exc.detail}', status=400, code='invalid')
        if http_status >= 400:
            raise WorkflowError(f'The change could not be applied: {data}', status=400, code='invalid')
        before = req.status
        req.item_master_id = data.get('id') if isinstance(data, dict) else None
        req.status = MCR.APPROVED
        req.reviewer = user
        req.decided_at = timezone.now()
        req.remarks = remarks or ''
        req.save(update_fields=['item_master', 'status', 'reviewer', 'decided_at', 'remarks', 'updated_at'])
        _event(req, WorkflowEvent.APPROVED, user, before, MCR.APPROVED, remarks=remarks, payload=req.payload)
    return req


def reject(user, req_id, remarks):
    remarks = (remarks or '').strip()
    if not remarks:
        raise WorkflowError('Rejection remarks are required.')
    with transaction.atomic():
        req = _locked(req_id)
        _check_reviewer(user, req)
        before = req.status
        req.status = MCR.REJECTED
        req.reviewer = user
        req.decided_at = timezone.now()
        req.remarks = remarks
        req.save(update_fields=['status', 'reviewer', 'decided_at', 'remarks', 'updated_at'])
        _event(req, WorkflowEvent.REJECTED, user, before, MCR.REJECTED, remarks=remarks)
    return req


# ---------------------------------------------------------------- Admin: teams

def _check_user(user):
    if user is None or not user.is_active:
        raise WorkflowError('User not found or inactive.')


def create_team(by, code, name):
    code = (code or '').strip().upper()
    name = (name or '').strip()
    if not code or not name:
        raise WorkflowError('Team code and name are required.')
    if Team.objects.filter(code=code).exists():
        raise WorkflowError(f'Team {code} already exists.')
    with transaction.atomic():
        team = Team.objects.create(code=code, name=name)
        _event(action=WorkflowEvent.TEAM_CREATED, actor=by, team=team, remarks=f'{code} - {name}')
    return team


def update_team(by, team, name=None, is_active=None):
    with transaction.atomic():
        changes = []
        if name is not None and name.strip() and name.strip() != team.name:
            changes.append(f'name: {team.name} -> {name.strip()}')
            team.name = name.strip()
        if is_active is not None and bool(is_active) != team.is_active:
            changes.append('activated' if is_active else 'deactivated')
            team.is_active = bool(is_active)
        if changes:
            team.save()
            _event(action=WorkflowEvent.TEAM_UPDATED, actor=by, team=team, remarks='; '.join(changes))
    return team


def set_leader(by, team, user):
    """Make user the team's TL (None = no TL). Their TL dashboard works at once: nothing else to set up.
    Pending requests of the team move to the new TL with it."""
    if user is not None:
        _check_user(user)
        membership = TeamMembership.objects.filter(user=user).select_related('team').first()
        if membership:
            raise WorkflowError(f'{display_name(user)} is a member of team {membership.team.code}. '
                                'Remove them from that team before making them a Team Leader.')
    with transaction.atomic():
        team = Team.objects.select_for_update().get(pk=team.pk)
        old = team.leader
        if (old.id if old else None) == (user.id if user else None):
            return team
        team.leader = user
        team.save(update_fields=['leader', 'updated_at'])
        _event(action=WorkflowEvent.LEADER_CHANGED, actor=by, team=team, subject_user=user,
               remarks=f'{display_name(old) or "none"} -> {display_name(user) or "none"}')
    return team


def add_members(by, team, users):
    """Put the users in the team (moving them from another team). Already submitted requests stay with the team
    they were submitted to."""
    for user in users:
        _check_user(user)
        led = Team.objects.filter(leader=user).first()
        if led:
            raise WorkflowError(f'{display_name(user)} is the Team Leader of {led.code} and cannot be a team member.')
    with transaction.atomic():
        for user in users:
            current = TeamMembership.objects.select_related('team').filter(user=user).first()
            if current and current.team_id == team.id:
                continue
            remarks = f'moved from {current.team.code}' if current else ''
            TeamMembership.objects.update_or_create(user=user, defaults={'team': team, 'assigned_by': by})
            _event(action=WorkflowEvent.MEMBER_ADDED, actor=by, team=team, subject_user=user, remarks=remarks)


def remove_member(by, team, user):
    with transaction.atomic():
        deleted, _ = TeamMembership.objects.filter(user=user, team=team).delete()
        if not deleted:
            raise WorkflowError('This user is not a member of the team.', status=404)
        _event(action=WorkflowEvent.MEMBER_REMOVED, actor=by, team=team, subject_user=user)
