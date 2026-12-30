"""
Material change workflow: every status change and every team / TL change goes through this module.

    Save (employee)      -> DRAFT          visible to the author only; the material record is not touched
    Submit (employee)    -> SUBMITTED      goes to the TL of the team that owns the material's class
                                           (TeamMaterialClass); a class no team owns goes to the author's team TL.
                                           Only members of the owning team may save / submit its materials.
    Approve (TL / Admin) -> PENDING_PM     sent on to the Project Manager; the material record is not touched yet
    Approve (PM / Admin) -> APPROVED       the saved change is written to the material record (same code as a
                                           direct save: library/services/item_master_writer.py)
    Reject (TL, PM, Admin) -> REJECTED     back to the author with remarks; the author corrects and resubmits (to the TL)
    Withdraw (employee)  -> WITHDRAWN      a draft or rejected request is dropped

Project 1101 uses the same requests, approvals and history for its own materials: project_materials.py. Everything here is
about Project 1100 unless it is called with auto=True (a session of Project 1101).

Each change locks the request row, checks the move is allowed and writes a WorkflowEvent in one transaction.
"""
import copy
import logging
from datetime import datetime, time, timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import DatabaseError, IntegrityError, transaction
from django.db.models import Case, CharField, Exists, OuterRef, Q, Subquery, Value, When
from django.db.models.functions import Concat
from django.utils import timezone
from rest_framework import serializers as drf_serializers

from core.permissions import user_is_admin
from library.models import (
    ClassificationMaster, ItemMaster, ItemMasterManufacturerReference, ItemSource, ManufacturerReferenceDetails,
)

from .models import (
    MaterialChangeRequest as MCR, Team, TeamMaterialClass, TeamMembership, TLNotification, WorkflowEvent,
)

logger = logging.getLogger(__name__)

PM_ROLE = 'Project Manager'
TL_ROLE = 'Team Leader'
# team code <-> User.team (User Management "Team"), kept in step with the team membership
TEAM_LABELS = {'MECH': 'Mechanical', 'ELEC': 'Electrical', 'INST': 'Instrument'}


class WorkflowError(Exception):
    def __init__(self, message, status=400, code=''):
        super().__init__(message)
        self.message = message
        self.status = status
        self.code = code


def of_project(qs, auto=False, prefix=''):
    """Only the requests of Project 1101 (auto), or only those of Project 1100. prefix leads to the request; rows
    without a request (team changes) belong to Project 1100."""
    return qs.filter(**{f'{prefix}project_material__isnull': not auto})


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


def is_project_manager(user):
    """Users of the Project Manager role give the final approval (after the TL)."""
    return bool(user and user.is_authenticated and user.is_active and user.role_id
                and user.role.name.lower() == PM_ROLE.lower())


def material_class(template_id):
    """(team owning the class or None, class label such as 'PIPE, METALLIC') of a template."""
    template = (ClassificationMaster.objects.select_related('noun', 'modifier1')
                .filter(template_id=template_id).first())
    if template is None:
        return None, ''
    label = template.noun.noun_name + (f', {template.modifier1.modifier_name}' if template.modifier1_id else '')
    rules = TeamMaterialClass.objects.select_related('team').filter(noun_id=template.noun_id, team__is_active=True)
    rule = (rules.filter(modifier1_id=template.modifier1_id).first() if template.modifier1_id else None) \
        or rules.filter(modifier1__isnull=True).first()
    return (rule.team if rule else None), label


# ---------------------------------------------------------------- which material classes a user may see

def class_scope(user):
    """The material classes a user may see, open and submit, as (noun_id, modifier1_id or None = any modifier).
    None = no restriction: admins, Project Managers and users who neither lead nor belong to a team (as before).
    Team members, and Team Leaders of a team without a discipline: only the classes of their team(s)
    (TeamMaterialClass); a class no team owns is not theirs either. A team's TL with a discipline is limited by the
    discipline instead (discipline_scope)."""
    if not user or not user.is_authenticated or user_is_admin(user) or is_project_manager(user):
        return None
    team_ids = set(led_teams(user).filter(discipline__isnull=True).values_list('id', flat=True))
    own = user_team(user)
    if own is not None and not own.assigned_only:      # assigned-only members: their assignments instead
        team_ids.add(own.id)
    if not team_ids:
        return None
    return list(TeamMaterialClass.objects.filter(team_id__in=team_ids, team__is_active=True)
                .values_list('noun_id', 'modifier1_id'))


def class_filter(user, prefix=''):
    """Q limiting rows to the user's classes (prefix leads to the noun / modifier1 fields), or None (no limit)."""
    scope = class_scope(user)
    if scope is None:
        return None
    q = Q(pk__in=[])                     # no class at all: nothing
    for noun_id, modifier1_id in scope:
        rule = Q(**{f'{prefix}noun_id': noun_id})
        if modifier1_id is not None:
            rule &= Q(**{f'{prefix}modifier1_id': modifier1_id})
        q |= rule
    return q


def restrict_to_classes(qs, user, prefix=''):
    q = class_filter(user, prefix)
    return qs if q is None else qs.filter(q)


def class_allowed(user, template_id):
    """May the user see / edit materials of this template (ClassificationMaster.template_id)?"""
    q = class_filter(user)
    if q is None and assigned_only_team(user) is None:
        return True
    try:
        template_id = int(template_id)
    except (TypeError, ValueError):
        return False
    if q is None:                                      # assigned-only member: a class they have materials of
        return template_id in assigned_template_ids(user)
    return ClassificationMaster.objects.filter(q, template_id=template_id).exists()


# ---------------------------------------------------------------- members who see only their assigned materials

NOT_ASSIGNED = 'This material is not assigned to you. Ask your Team Leader.'


def assigned_only_team(user):
    """The user's team when it is an assigned-only team (Team.assigned_only) and the user is a plain member of it:
    they see, open and submit only the materials assigned to them (Class screen). None for everyone else: Team
    Leaders, Admins, Project Managers and members of other teams keep their rules."""
    if not user or not user.is_authenticated or user_is_admin(user) or is_project_manager(user):
        return None
    if is_team_leader(user):
        return None
    own = user_team(user)
    return own if own is not None and own.assigned_only else None


def assigned_template_ids(user):
    """Classes (template ids) of the materials assigned to the user."""
    return set(ItemSource.objects.filter(assignment__user=user, classification_template__isnull=False)
               .values_list('classification_template_id', flat=True).distinct())


def assignment_refusal(user, item_code):
    """NOT_ASSIGNED when an assigned-only member works on a material not assigned to them, else None."""
    if assigned_only_team(user) is None:
        return None
    if not item_code or not ItemSource.objects.filter(material_code=str(item_code), assignment__user=user).exists():
        return NOT_ASSIGNED
    return None


CLASS_NOT_ALLOWED = 'This material class is not assigned to your team.'
DISCIPLINE_NOT_ALLOWED = 'This material belongs to another discipline.'


# ---------------------------------------------------------------- which disciplines a Team Leader may see

def discipline_scope(user):
    """The disciplines (DisciplineMaster ids) a Team Leader works on: those of the teams they lead (Team.discipline).
    None = no discipline restriction: admins, Project Managers, team members and anyone else (as before)."""
    if not user or not user.is_authenticated or user_is_admin(user) or is_project_manager(user):
        return None
    ids = set(led_teams(user).filter(discipline__isnull=False).values_list('discipline_id', flat=True))
    return ids or None


DISCIPLINE_TEMPLATES_TTL = 600     # seconds; materials rarely change discipline or class


def discipline_template_ids(discipline_ids):
    """The classes (template ids) that have materials in these disciplines; cached (one scan of the materials)."""
    key = 'workflow:discipline-templates:' + ','.join(str(i) for i in sorted(discipline_ids))
    ids = cache.get(key)
    if ids is None:
        ids = set(ItemSource.objects.filter(discipline_id__in=discipline_ids, classification_template__isnull=False)
                  .values_list('classification_template_id', flat=True).distinct())
        cache.set(key, ids, DISCIPLINE_TEMPLATES_TTL)
    return ids


def allowed_template_ids(user):
    """Classes (template ids) a discipline TL / assigned-only member may pick, or None (no such restriction)."""
    if assigned_only_team(user) is not None:
        return assigned_template_ids(user)
    disciplines = discipline_scope(user)
    return None if disciplines is None else discipline_template_ids(disciplines)


def restrict_materials(qs, user, prefix=''):
    """Material rows (ItemSource, or a model whose `prefix` leads to one) the user may see: their team's classes
    (team members) and their discipline (discipline TLs). Admins and Project Managers: everything."""
    qs = restrict_to_classes(qs, user, f'{prefix}classification_template__')
    disciplines = discipline_scope(user)
    if disciplines is not None:
        qs = qs.filter(**{f'{prefix}discipline_id__in': disciplines})
    if assigned_only_team(user) is not None:           # assigned-only members: their assigned materials only
        qs = qs.filter(**{f'{prefix}assignment__user': user})
    return qs


def material_refusal(user, item_code, template_id):
    """Message refusing to open / save a material, or None when the user may (class and discipline rules)."""
    if not class_allowed(user, template_id):
        return NOT_ASSIGNED if assigned_only_team(user) is not None else CLASS_NOT_ALLOWED
    refusal = assignment_refusal(user, item_code)
    if refusal:
        return refusal
    disciplines = discipline_scope(user)
    if disciplines is not None and item_code and not ItemSource.objects.filter(
            material_code=str(item_code), discipline_id__in=disciplines).exists():
        return DISCIPLINE_NOT_ALLOWED
    return None


def _check_class_team(user, template_id, own_team):
    """The team the request goes to: the class's team (the user must be in it), else the user's own team."""
    if own_team is not None and own_team.assigned_only:
        return own_team                    # the material was assigned by this team's TL: it goes back to them
    class_team, label = material_class(template_id)
    if class_team is None:
        return own_team
    if own_team is not None and own_team.id != class_team.id:
        raise WorkflowError(f'This material ({label}) belongs to the {class_team.name}. Only its members can '
                            f'submit changes to it.', status=403, code='other_team')
    return class_team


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

def _requests(auto):
    related = ['author', 'team__leader', 'reviewer', 'tl_reviewer', 'project_material' if auto else 'item_code']
    return of_project(MCR.objects.select_related(*related), auto)


def visible_requests(user, auto=False):
    """Requests the user may open: own requests; submitted ones of the teams they lead; those that reached the
    Project Manager for PMs; everything for admins."""
    qs = _requests(auto)
    if user_is_admin(user):
        return qs
    visible = Q(author=user) | (Q(team__leader=user, team__is_active=True) & ~Q(status=MCR.DRAFT))
    if is_project_manager(user):
        visible |= _reached_pm()
    return qs.filter(visible)


def _reached_pm():
    return Q(status=MCR.PENDING_PM) | (Q(tl_decided_at__isnull=False) & ~Q(status=MCR.DRAFT))


def pm_requests(user, auto=False):
    """The PM dashboard: requests the TL approved (waiting for the PM, or decided by the PM). All teams."""
    return _requests(auto).filter(_reached_pm())


def tl_requests(user, auto=False):
    """The TL dashboard: requests of the teams the user leads (all teams for admins). Drafts never show."""
    qs = _requests(auto).exclude(status=MCR.DRAFT)
    if user_is_admin(user):
        return qs.filter(team__isnull=False)
    return qs.filter(team__leader=user, team__is_active=True)


def can_review(user, req):
    """The TL decides a submitted request, the Project Manager one the TL approved; admins both."""
    if user_is_admin(user):
        return True
    if req.status == MCR.PENDING_PM:
        return is_project_manager(user)
    if req.tl_decided_at and is_project_manager(user):
        return True         # already decided by the PM: _check_reviewer says so (409), as for the TL
    return bool(req.team and req.team.is_active and req.team.leader_id == user.id)


# ---------------------------------------------------------------- materials and their current status

# in order of precedence: the first one that applies is the material's status
MATERIAL_STATUS = {
    'SUBMITTED': 'Waiting for approval',
    'PENDING_PM': 'Waiting for PM approval',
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
    qs = restrict_materials(qs, user)       # team members: their classes; discipline TLs: their discipline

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
            When(Exists(requests.filter(status=MCR.PENDING_PM)), then=Value('PENDING_PM')),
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


# ---------------------------------------------------------------- Daily Production (My Work)

DAILY_PRODUCTION_TARGET = 50        # material codes per user and day, unless another one was set (daily_targets.py)


def daily_production(user, day):
    """
    What the user did on one day, from the workflow history (read only): (requests, completed count).
    requests: one per material code the user saved or submitted that day, latest first, with worked_at = the last time.
    completed: the material codes the user submitted for approval for the first time that day. Sending a returned
    material again is work on that day, but the material is not counted a second time.
    Requests the user withdrew are left out, as in the other My Work counts.
    """
    start = datetime.combine(day, time.min)
    events = (of_project(WorkflowEvent.objects, prefix='request__')
              .filter(actor=user, request__author=user, at__gte=start, at__lt=start + timedelta(days=1),
                      action__in=(WorkflowEvent.SAVED, WorkflowEvent.SUBMITTED, WorkflowEvent.RESUBMITTED))
              .exclude(request__status=MCR.WITHDRAWN)
              .select_related('request__item_code').defer('payload').order_by('-at', '-id'))
    worked, completed = {}, set()
    for e in events:
        code = e.request.item_code_id
        if code not in worked:
            e.request.worked_at = e.at
            worked[code] = e.request
        if e.action == WorkflowEvent.SUBMITTED:
            completed.add(code)
    return list(worked.values()), len(completed)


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


def _locked(req_id, auto=False):
    try:
        return of_project(MCR.objects, auto).select_for_update(of=('self',)).select_related('team').get(pk=req_id)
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
    # a material of another team's class is refused before anything is saved (a user without a team is told at submit)
    _check_class_team(user, template_id, user_team(user))
    refusal = material_refusal(user, item_code, template_id)
    if refusal:
        raise WorkflowError(refusal, status=403, code='other_team')
    with transaction.atomic():
        req = (MCR.objects.select_for_update(of=('self',))
               .filter(item_code_id=item_code, template_id=template_id, status__in=MCR.OPEN).first())
        if req is not None and req.author_id != user.id:
            raise WorkflowError(_busy_message(req), status=409, code='busy')
        if req is not None and req.status == MCR.SUBMITTED:
            raise WorkflowError('This change is already submitted and waiting for Team Leader approval.',
                                status=409, code='submitted')
        if req is not None and req.status == MCR.PENDING_PM:
            raise WorkflowError('This change is approved by the Team Leader and waiting for Project Manager '
                                'approval.', status=409, code='submitted')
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
    team = _check_class_team(user, req.template_id, team)
    refusal = material_refusal(user, req.item_code_id, req.template_id)
    if refusal:
        raise WorkflowError(refusal, status=403, code='other_team')
    return _send_to_team_leader(user, req, team)


def _send_to_team_leader(user, req, team):
    if team.leader_id is None:
        raise WorkflowError(f'Team {team.code} has no Team Leader yet. Ask the Admin to assign one.')
    before = req.status
    req.team = team
    req.status = MCR.SUBMITTED
    req.revision += 1
    req.submitted_at = timezone.now()
    req.reviewer = None
    req.decided_at = None
    # a resubmission starts again at the TL
    req.tl_reviewer = None
    req.tl_decided_at = None
    req.tl_remarks = ''
    req.save(update_fields=['team', 'status', 'revision', 'submitted_at', 'reviewer', 'decided_at',
                            'tl_reviewer', 'tl_decided_at', 'tl_remarks', 'updated_at'])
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
    if req.project_material_id:
        return False                                  # Project 1101: locked while it waits for approval
    master = _master(req.item_code_id, req.template_id)
    if master is None:
        return req.base_modified is not None          # the record was deleted
    return req.base_modified is None or master.modified_date > req.base_modified


def _check_reviewer(user, req):
    if not can_review(user, req):
        raise WorkflowError('Request not found.', status=404)
    if req.author_id == user.id and not user_is_admin(user):
        raise WorkflowError('You cannot approve or reject your own request.', status=403)
    if req.status not in (MCR.SUBMITTED, MCR.PENDING_PM):
        by = f' by {display_name(req.reviewer)}' if req.reviewer else ''
        raise WorkflowError(f'This request is already {req.get_status_display().lower()}{by}.', status=409,
                            code='decided')


def approve(user, req_id, remarks='', force=False, auto=False):
    """TL approval (SUBMITTED): send the request on to the Project Manager.
    PM approval (PENDING_PM): write the change to the material record, then mark the request approved.
    Project 1101: the material holds its data since Submit, there is nothing to write.
    All or nothing."""
    with transaction.atomic():
        req = _locked(req_id, auto)
        _check_reviewer(user, req)
        if is_stale(req) and not force:
            raise WorkflowError('The material record was changed after this request was created. '
                                'Approving will overwrite those changes. Approve anyway, or reject so the '
                                'employee can review the latest data.', status=409, code='stale')
        if req.status == MCR.SUBMITTED:
            req.status = MCR.PENDING_PM
            req.tl_reviewer = user
            req.tl_decided_at = timezone.now()
            req.tl_remarks = remarks or ''
            req.remarks = remarks or ''
            req.save(update_fields=['status', 'tl_reviewer', 'tl_decided_at', 'tl_remarks', 'remarks', 'updated_at'])
            _event(req, WorkflowEvent.TL_APPROVED, user, MCR.SUBMITTED, MCR.PENDING_PM, remarks=remarks)
            return req
        if not req.project_material_id:
            _write_material(req)
        before = req.status
        req.status = MCR.APPROVED
        req.reviewer = user
        req.decided_at = timezone.now()
        req.remarks = remarks or ''
        req.save(update_fields=['item_master', 'status', 'reviewer', 'decided_at', 'remarks', 'updated_at'])
        _event(req, WorkflowEvent.APPROVED, user, before, MCR.APPROVED, remarks=remarks, payload=req.payload)
    return req


def _write_material(req):
    """Writes the change to the Project 1100 material record."""
    from library.services.item_master_writer import save_enrichment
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
    req.item_master_id = data.get('id') if isinstance(data, dict) else None


def reject(user, req_id, remarks, auto=False):
    remarks = (remarks or '').strip()
    if not remarks:
        raise WorkflowError('Rejection remarks are required.')
    with transaction.atomic():
        req = _locked(req_id, auto)
        _check_reviewer(user, req)
        before = req.status
        req.status = MCR.REJECTED
        req.reviewer = user
        req.decided_at = timezone.now()
        req.remarks = remarks
        req.save(update_fields=['status', 'reviewer', 'decided_at', 'remarks', 'updated_at'])
        _event(req, WorkflowEvent.REJECTED, user, before, MCR.REJECTED, remarks=remarks)
        if before == MCR.PENDING_PM:
            _notify_tl_of_pm_rejection(req, remarks)
    return req


def _notify_tl_of_pm_rejection(req, remarks):
    """Notify the Team Leader of the request's team. Never stops the rejection: a failure is only logged."""
    leader_id = req.team.leader_id if req.team else None
    if leader_id is None:
        return
    try:
        with transaction.atomic():      # savepoint: a failed insert leaves the rejection's transaction usable
            TLNotification.objects.create(recipient_id=leader_id, request=req, rejection_notes=remarks)
    except DatabaseError:
        logger.exception('Could not notify the Team Leader of the rejection of request %s', req.pk)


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
        # User Management "Team" follows: the new TL shows this team, the old one no longer does
        label = TEAM_LABELS.get(team.code)
        if label:
            if user is not None:
                _set_team_label(user, team)
            if old is not None and old.team == label and not Team.objects.filter(leader=old, code=team.code).exists():
                _set_team_label(old, None)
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
            _set_team_label(user, team)
            _event(action=WorkflowEvent.MEMBER_ADDED, actor=by, team=team, subject_user=user, remarks=remarks)


def remove_member(by, team, user):
    with transaction.atomic():
        deleted, _ = TeamMembership.objects.filter(user=user, team=team).delete()
        if not deleted:
            raise WorkflowError('This user is not a member of the team.', status=404)
        _set_team_label(user, None)
        _event(action=WorkflowEvent.MEMBER_REMOVED, actor=by, team=team, subject_user=user)


# ---------------------------------------------------------------- User Management "Team" <-> team membership

def _set_team_label(user, team):
    """Show the user's team in User Management (User.team); a team other than MECH / ELEC / INST shows blank."""
    label = TEAM_LABELS.get(team.code, '') if team else ''
    if user.team != label:
        user.team = label
        user.save(update_fields=['team'])


def has_tl_role(user):
    return bool(user and user.role_id and user.role.name.lower() == TL_ROLE.lower())


def assign_team_by_label(by, user, label):
    """User Management (or Django admin) set the user's Team ('' = none) in Team Management:
    a user of the Team Leader role becomes that team's Team Leader, anyone else a member of it."""
    team = None
    if label:
        code = next((c for c, lbl in TEAM_LABELS.items() if lbl == label), None)
        team = Team.objects.filter(code=code).first() if code else None
        if team is None:
            raise WorkflowError(f'There is no {label} team in Team Management.')
    with transaction.atomic():
        current = TeamMembership.objects.select_related('team').filter(user=user).first()
        if has_tl_role(user):
            if team is not None and team.leader_id not in (None, user.id):
                raise WorkflowError(f'The {team.name} already has a Team Leader ({display_name(team.leader)}). '
                                    'Change it in Team Management first.')
            if current:
                remove_member(by, current.team, user)
            # the team shown in User Management is the one they lead
            for led in Team.objects.filter(leader=user, code__in=TEAM_LABELS).exclude(pk=getattr(team, 'pk', None)):
                set_leader(by, led, None)
            if team is not None:
                set_leader(by, team, user)
            _set_team_label(user, team)
            return
        if team is None:
            if current:
                remove_member(by, current.team, user)
            return
        if current and current.team_id == team.id:
            return
        add_members(by, team, [user])
