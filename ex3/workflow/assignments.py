"""
Class assignment: a discipline Team Leader hands the materials of a class to the members of their team.

    Fully Assigned   every material of the class (in the team's discipline) goes to one member
    Split            a number of the class's still unassigned materials goes to each chosen member

A class = one Classification Master template (Noun + Modifiers). Its materials = ItemSource rows of that template
in the team's discipline. Each assigned material gets one MaterialAssignment row (item_code is unique: a material is
never assigned twice, and the material record itself is never copied or changed). ClassAssignment is the
assignment (who, which class, how many, by whom, when); removing it frees its materials again.

Every change locks the team row, so two TLs / tabs cannot hand out the same materials at the same time, and writes a
WorkflowEvent (CLASS_ASSIGNED / CLASS_UNASSIGNED) to the workflow history.
Only the TL of the team may change its assignments; admins and Project Managers may look at every team's.
"""
from django.db import transaction
from django.db.models import Count, Exists, OuterRef, Q, Sum

from core.permissions import user_is_admin
from library.models import ClassificationMaster, ClassificationValue, ItemMaster, ItemSource

from .models import ClassAssignment as CA, MaterialAssignment as MA, MaterialChangeRequest as MCR, Team, TeamMembership, WorkflowEvent
from .services import WorkflowError, _event, display_name, is_project_manager, restrict_materials

BULK = 5000


# ---------------------------------------------------------------- who may see / change which team

def assignment_teams(user):
    """Teams whose assignments the user may open: the discipline teams they lead; every discipline team for admins
    and Project Managers."""
    teams = Team.objects.filter(is_active=True, discipline__isnull=False).select_related('discipline', 'leader')
    if user_is_admin(user) or is_project_manager(user):
        return teams
    return teams.filter(leader=user)


def can_manage(user, team):
    """Only the team's own Team Leader assigns its classes."""
    return bool(team and team.leader_id == user.id and team.is_active and team.discipline_id)


def team_for(user, team_id=None, manage=False):
    teams = assignment_teams(user)
    team = teams.filter(pk=team_id).first() if team_id else teams.first()
    if team is None:
        raise WorkflowError('Team not found, or it has no discipline.', status=404)
    if manage and not can_manage(user, team):
        raise WorkflowError('Only the Team Leader of this team can assign its classes.', status=403)
    return team


# ---------------------------------------------------------------- classes, counts, summary

def class_names(template_ids):
    """template_id -> 'NOUN MODIFIER1 …' (the Class name, as in Material Enrichment Update)."""
    names = {}
    rows = (ClassificationMaster.objects.filter(template_id__in=template_ids)
            .select_related('noun', 'modifier1', 'modifier2', 'modifier3'))
    for t in rows:
        names[t.template_id] = ' '.join(
            [t.noun.noun_name] + [m.modifier_name for m in (t.modifier1, t.modifier2, t.modifier3) if m])
    return names


def _class_materials(team, template_id):
    return ItemSource.objects.filter(discipline_id=team.discipline_id, classification_template_id=template_id)


def _completed():
    """Q for an ItemSource material that is already completed, by the same rule as the Material Enrichment Update
    list (library/views.py, item_code dropdown): its ClassificationValue is completed, or it has no
    ClassificationValue and its ItemMaster record (no classification) is completed. Those materials are not shown
    there, so the Class screen neither counts them as open nor hands them out."""
    code = OuterRef('material_code')
    has_cv = Exists(ClassificationValue.objects.filter(item_code_id=code))
    cv_done = Exists(ClassificationValue.objects.filter(item_code_id=code, isCompleted=True))
    im_done = Exists(ItemMaster.objects.filter(item_code_id=code, classification__isnull=True, isCompleted=True))
    return Q(cv_done) | (~Q(has_cv) & Q(im_done))


def pending_count(user):
    """Enrichment Queue (My Work): the materials the user still has to work on. Those Material Enrichment Update lists for
    them (their classes / discipline / assignments, not completed), without the ones waiting for approval: they are under
    Submitted Items, and count here again when they are returned. One row per material code (ItemSource)."""
    waiting = Exists(MCR.objects.filter(item_code_id=OuterRef('material_code'), status__in=(MCR.SUBMITTED, MCR.PENDING_PM)))
    return (restrict_materials(ItemSource.objects.filter(classification_template__isnull=False), user)
            .exclude(_completed()).exclude(waiting).count())


def _is_assigned():
    return Exists(MA.objects.filter(item_code_id=OuterRef('material_code')))


def _unassigned(team, template_id):
    """Materials of the class that are neither assigned nor completed (what Split hands out)."""
    return _class_materials(team, template_id).exclude(_is_assigned()).exclude(_completed())


def _members(team):
    return {m.user_id: m.user for m in TeamMembership.objects.select_related('user')
            .filter(team=team, user__is_active=True)}


def overview(user, team):
    """Everything the Class screen shows for one team."""
    rows = (ItemSource.objects.filter(discipline_id=team.discipline_id, classification_template__isnull=False)
            .values('classification_template_id').annotate(n=Count('id')).order_by())
    totals = {r['classification_template_id']: r['n'] for r in rows}
    base = ItemSource.objects.filter(discipline_id=team.discipline_id, classification_template__isnull=False)
    # completed materials per class, and the open ones = not completed and not assigned yet
    completed = {r['classification_template_id']: r['n'] for r in base.filter(_completed())
                 .values('classification_template_id').annotate(n=Count('id')).order_by()}
    open_free = {r['classification_template_id']: r['n'] for r in base.exclude(_completed()).exclude(_is_assigned())
                 .values('classification_template_id').annotate(n=Count('id')).order_by()}
    # Assigned = incomplete materials given to a user (a completed one counts only under Completed, so
    # Materials = Assigned + Unassigned + Completed). The assignment history (allocations) is unchanged.
    open_taken = {r['classification_template_id']: r['n'] for r in base.exclude(_completed()).filter(_is_assigned())
                  .values('classification_template_id').annotate(n=Count('id')).order_by()}
    names = class_names(totals.keys())
    batches = list(CA.objects.filter(team=team).select_related('user', 'assigned_by'))

    per_class = {}
    for b in batches:
        per_class.setdefault(b.template_id, []).append(b)

    classes = []
    for tid, total in totals.items():
        own = per_class.get(tid, [])
        assigned = open_taken.get(tid, 0)
        if not own:
            state = 'NONE'
        elif any(b.mode == CA.SPLIT for b in own):
            state = 'SPLIT'
        else:
            state = 'FULL'
        classes.append({
            'template_id': tid, 'class_name': names.get(tid, str(tid)), 'total': total, 'assigned': assigned,
            'completed': completed.get(tid, 0),
            'remaining': open_free.get(tid, 0),           # not completed and not assigned: what can be given out
            'state': state,
            'allocations': [{'id': b.id, 'user_id': b.user_id, 'user_name': display_name(b.user), 'count': b.count,
                             'mode': b.mode} for b in own],
        })
    classes.sort(key=lambda c: c['class_name'])

    members = _members(team)
    by_user = {}
    for b in batches:
        u = by_user.setdefault(b.user_id, {'user_id': b.user_id, 'user_name': display_name(b.user), 'materials': 0,
                                           'classes': [], 'is_member': b.user_id in members})
        u['materials'] += b.count
        if b.class_name not in u['classes']:
            u['classes'].append(b.class_name)
    for uid, member in members.items():
        by_user.setdefault(uid, {'user_id': uid, 'user_name': display_name(member), 'materials': 0, 'classes': [],
                                 'is_member': True})

    total_materials = sum(totals.values())
    assigned_materials = sum(c['assigned'] for c in classes)
    remaining_materials = sum(c['remaining'] for c in classes)
    return {
        'team': {'id': team.id, 'code': team.code, 'name': team.name, 'discipline': team.discipline.discipline,
                 'leader': display_name(team.leader) if team.leader_id else None},
        'can_manage': can_manage(user, team),
        'summary': {
            'total_materials': total_materials,
            'total_classes': len(classes),
            'fully_assigned_classes': sum(1 for c in classes if c['state'] == 'FULL'),
            'split_classes': sum(1 for c in classes if c['state'] == 'SPLIT'),
            'assigned_materials': assigned_materials,
            'completed_materials': sum(c['completed'] for c in classes),
            'remaining_materials': remaining_materials,
        },
        'classes': classes,
        'users': sorted(by_user.values(), key=lambda u: u['user_name'].lower()),
        'members': [{'id': uid, 'name': display_name(u)} for uid, u in
                    sorted(members.items(), key=lambda kv: display_name(kv[1]).lower())],
    }


ITEM_STATUSES = ('incomplete', 'completed', 'all')


def class_items(team, template_id, item_status='incomplete'):
    """The material codes of one class (team's discipline) with completed yes / no and the user they are assigned
    to. item_status: incomplete | completed | all. Read only."""
    tid = _template_id(template_id)
    if item_status not in ITEM_STATUSES:
        raise WorkflowError('Status must be incomplete, completed or all.')
    qs = _class_materials(team, tid).annotate(done=_completed_expr())
    if item_status == 'incomplete':
        qs = qs.filter(done=False)
    elif item_status == 'completed':
        qs = qs.filter(done=True)
    users = {m.item_code_id: display_name(m.user) for m in MA.objects.select_related('user')
             .filter(item_code__discipline_id=team.discipline_id, item_code__classification_template_id=tid)}
    rows = list(qs.order_by('material_code').values('material_code', 'done'))
    details = _completion_details([r['material_code'] for r in rows if r['done']])
    notes = _returned_notes([r['material_code'] for r in rows])
    items = []
    for r in rows:
        code = r['material_code']
        by, at = details.get(code, (None, None)) if r['done'] else (None, None)
        items.append({'material_code': code, 'completed': r['done'], 'assigned_to': users.get(code),
                      'completed_by': by,
                      'completed_date': at.strftime('%Y-%m-%d') if at else None,
                      'completed_time': at.strftime('%H:%M:%S') if at else None,
                      'returned_note': notes.get(code)})
    return {'template_id': tid, 'class_name': class_names([tid]).get(tid, str(tid)), 'status': item_status,
            'count': len(items), 'items': items}


def _user_names(ids):
    from django.contrib.auth import get_user_model
    return {u.id: display_name(u) for u in get_user_model().objects.filter(id__in={i for i in ids if i})}


def _completion_details(codes):
    """material code -> (completed by, completed at) for completed materials. Read only; nothing is changed.
    Completed through the workflow: the author of the latest approved change request and its approval time.
    Otherwise (saved as completed directly): the user and time that last saved the completed record
    (ClassificationValue, or ItemMaster when the material has no ClassificationValue)."""
    from .models import MaterialChangeRequest as MCR
    found = {}
    for r in (MCR.objects.filter(item_code_id__in=codes, status=MCR.APPROVED, decided_at__isnull=False)
              .select_related('author').order_by('item_code_id', '-decided_at')):
        if r.item_code_id not in found and (r.payload or {}).get('isenrichedCompleted'):
            found[r.item_code_id] = (display_name(r.author), r.decided_at)
    rest = [c for c in codes if c not in found]
    raw = {}
    for cv in ClassificationValue.objects.filter(item_code_id__in=rest, isCompleted=True).order_by('-modified_date'):
        raw.setdefault(cv.item_code_id, (cv.modified_by or cv.created_by, cv.modified_date))
    for im in ItemMaster.objects.filter(item_code_id__in=[c for c in rest if c not in raw],
                                        classification__isnull=True, isCompleted=True).order_by('-modified_date'):
        raw.setdefault(im.item_code_id, (im.modified_by or im.created_by, im.modified_date))
    names = _user_names(uid for uid, _ in raw.values())
    for code, (uid, at) in raw.items():
        found[code] = (names.get(uid), at)
    return found


def _returned_notes(codes):
    """material code -> remarks of the latest return (TL / PM rejection) of its change requests."""
    notes = {}
    for e in (WorkflowEvent.objects.filter(action=WorkflowEvent.REJECTED, request__item_code_id__in=codes)
              .order_by('-at', '-id').values('request__item_code_id', 'remarks')):
        notes.setdefault(e['request__item_code_id'], e['remarks'] or None)
    return notes


def _completed_expr():
    """_completed() as a boolean expression to annotate (True = completed)."""
    from django.db.models import BooleanField, ExpressionWrapper
    return ExpressionWrapper(_completed(), output_field=BooleanField())


# ---------------------------------------------------------------- changes

def _member(team, user_id):
    try:
        user_id = int(user_id)
    except (TypeError, ValueError):
        raise WorkflowError('Select a user.')
    m = TeamMembership.objects.select_related('user').filter(team=team, user_id=user_id, user__is_active=True).first()
    if m is None:
        raise WorkflowError('The selected user is not an active member of this team.')
    return m.user


def _template_id(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        raise WorkflowError('Select a class.')


def _give(by, team, template_id, name, user, mode, codes):
    """One ClassAssignment for these material codes, its MaterialAssignment rows and the history entry."""
    batch = CA.objects.create(team=team, discipline_id=team.discipline_id, template_id=template_id, class_name=name,
                              user=user, mode=mode, count=len(codes), assigned_by=by)
    MA.objects.bulk_create([MA(item_code_id=c, assignment=batch, user=user) for c in codes], batch_size=BULK)
    _event(action=WorkflowEvent.CLASS_ASSIGNED, actor=by, team=team, subject_user=user,
           remarks=f'{name}: {len(codes):,} material(s) ({"fully assigned" if mode == CA.FULL else "split"})')
    return batch


def assign_full(by, team, template_ids, user_id):
    """Fully Assigned: each selected class, all of its materials, to one member. A class must not be assigned yet."""
    if not can_manage(by, team):
        raise WorkflowError('Only the Team Leader of this team can assign its classes.', status=403)
    tids = sorted({_template_id(t) for t in (template_ids or [])})
    if not tids:
        raise WorkflowError('Select at least one class.')
    user = _member(team, user_id)
    names = class_names(tids)
    with transaction.atomic():
        Team.objects.select_for_update().get(pk=team.pk)          # one assignment change per team at a time
        batches = []
        for tid in tids:
            name = names.get(tid, str(tid))
            if not _class_materials(team, tid).exists():
                raise WorkflowError(f'{name} has no {team.discipline.discipline} materials.')
            # only the materials not completed yet are handed out
            codes = list(_class_materials(team, tid).exclude(_completed()).order_by('material_code')
                         .values_list('material_code', flat=True))
            if not codes:
                raise WorkflowError(f'All materials of {name} are completed: there is nothing to assign.',
                                    status=409, code='completed')
            assigned = CA.objects.filter(team=team, template_id=tid).aggregate(n=Sum('count'))['n'] or 0
            if assigned:
                raise WorkflowError(f'{name} is already assigned ({assigned:,} of {len(codes):,}). Use Split for the '
                                    f'{len(codes) - assigned:,} remaining materials.', status=409, code='assigned')
            batches.append(_give(by, team, tid, name, user, CA.FULL, codes))
    return batches


def assign_split(by, team, template_id, allocations):
    """Split: from the class's unassigned materials, the given number to each member. Never more than remain."""
    if not can_manage(by, team):
        raise WorkflowError('Only the Team Leader of this team can assign its classes.', status=403)
    tid = _template_id(template_id)
    name = class_names([tid]).get(tid, str(tid))
    wanted = {}
    for a in allocations or []:
        try:
            count = int((a or {}).get('count'))
        except (TypeError, ValueError):
            raise WorkflowError('Enter a whole number of materials for each user.')
        if count <= 0:
            raise WorkflowError('Each allocation must be at least 1 material.')
        user = _member(team, (a or {}).get('user_id'))
        wanted[user.id] = (user, wanted.get(user.id, (user, 0))[1] + count)   # same user twice: added up
    if not wanted:
        raise WorkflowError('Add at least one user and a number of materials.')
    total_wanted = sum(c for _, c in wanted.values())
    with transaction.atomic():
        Team.objects.select_for_update().get(pk=team.pk)          # one assignment change per team at a time
        free = list(_unassigned(team, tid).order_by('material_code').values_list('material_code', flat=True))
        if not _class_materials(team, tid).exists():
            raise WorkflowError(f'{name} has no {team.discipline.discipline} materials.')
        if total_wanted > len(free):
            raise WorkflowError(f'Only {len(free):,} open materials of {name} are unassigned; {total_wanted:,} were '
                                'requested.', status=409, code='too_many')
        batches, start = [], 0
        for user, count in wanted.values():
            batches.append(_give(by, team, tid, name, user, CA.SPLIT, free[start:start + count]))
            start += count
    return batches


def unassign(by, team, assignment_id):
    """Remove one assignment: its materials become unassigned again."""
    if not can_manage(by, team):
        raise WorkflowError('Only the Team Leader of this team can change its assignments.', status=403)
    with transaction.atomic():
        Team.objects.select_for_update().get(pk=team.pk)
        batch = CA.objects.select_related('user').filter(pk=assignment_id, team=team).first()
        if batch is None:
            raise WorkflowError('Assignment not found.', status=404)
        _event(action=WorkflowEvent.CLASS_UNASSIGNED, actor=by, team=team, subject_user=batch.user,
               remarks=f'{batch.class_name}: {batch.count:,} material(s) unassigned')
        batch.delete()                                            # its MaterialAssignment rows go with it
