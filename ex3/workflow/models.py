"""
Employee -> Team Leader approval of material changes.

Team               MECH / ELEC / INST, each with one Team Leader (leader).
TeamMembership     employee -> team (one team per employee). The employee's TL is always team.leader,
                   so changing a team's TL moves every member (and every pending request) at once.
MaterialChangeRequest
                   one employee's change to one material (Material Code + template): the exact body of a
                   PUT im-dropdown/ save, kept until the TL and then the Project Manager approve it. Only then is the
                   material record written.
TeamMaterialClass  material class (noun + modifier1 of the template) -> team: a request for a material of that class
                   goes to that team's TL, and only members of that team may submit it.
WorkflowEvent      append-only history: who saved, submitted, approved, rejected, and team / TL changes.

The TL dashboard is not a per-TL record: it is the requests of the teams the logged-in user leads
(workflow/services.py tl_requests), so a new TL has a dashboard as soon as they are set as a team's leader.
"""
from django.conf import settings
from django.db import models
from django.db.models import Q


class Team(models.Model):
    code = models.CharField(max_length=10, unique=True)          # MECH, ELEC, INST
    name = models.CharField(max_length=100)
    leader = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True,
                               related_name='led_teams')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'mdm_team'
        ordering = ['code']

    def __str__(self):
        return self.code


class TeamMembership(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='team_membership')
    team = models.ForeignKey(Team, on_delete=models.PROTECT, related_name='memberships')
    assigned_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    assigned_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'mdm_team_membership'

    def __str__(self):
        return f'{self.user} -> {self.team}'


class TeamMaterialClass(models.Model):
    """A material class owned by a team. modifier1 empty = every modifier of the noun (e.g. all BEARING templates)."""
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='material_classes')
    noun = models.ForeignKey('library.NounMaster', on_delete=models.CASCADE, related_name='+')
    modifier1 = models.ForeignKey('library.ModifierMaster', on_delete=models.CASCADE, null=True, blank=True,
                                  related_name='+')

    class Meta:
        db_table = 'mdm_team_material_class'
        ordering = ['team__code', 'noun__noun_name']
        constraints = [
            models.UniqueConstraint(fields=['noun', 'modifier1'], name='uq_team_material_class'),
            models.UniqueConstraint(fields=['noun'], condition=Q(modifier1__isnull=True),
                                    name='uq_team_material_class_any_modifier'),
        ]

    def __str__(self):
        return f'{self.team.code}: {self.noun}' + (f', {self.modifier1}' if self.modifier1_id else '')


class MaterialChangeRequest(models.Model):
    DRAFT = 'DRAFT'
    SUBMITTED = 'SUBMITTED'
    PENDING_PM = 'PENDING_PM'          # approved by the TL, waiting for the Project Manager
    APPROVED = 'APPROVED'
    REJECTED = 'REJECTED'
    WITHDRAWN = 'WITHDRAWN'
    STATUS_CHOICES = [(DRAFT, 'Draft'), (SUBMITTED, 'Submitted'), (PENDING_PM, 'Waiting for PM'),
                      (APPROVED, 'Approved'), (REJECTED, 'Rejected'), (WITHDRAWN, 'Withdrawn')]
    # a material has at most one of these at a time (constraint below)
    OPEN = (DRAFT, SUBMITTED, PENDING_PM, REJECTED)

    item_code = models.ForeignKey('library.ItemSource', to_field='material_code', db_column='item_code',
                                  on_delete=models.PROTECT, related_name='change_requests')
    template_id = models.BigIntegerField()                     # ClassificationMaster.template_id
    item_master = models.ForeignKey('library.ItemMaster', on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='change_requests')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='material_requests')
    # set from the author's team when submitted: the request stays with that team's TL
    team = models.ForeignKey(Team, on_delete=models.PROTECT, null=True, blank=True, related_name='requests')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                 related_name='+')
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=DRAFT)
    # body of PUT im-dropdown/: {enriched_data, enriched_mf_data, isenrichedCompleted}
    payload = models.JSONField()
    # the material record when the request was started (None: not enriched yet); used to warn the TL when
    # the record was changed by someone else in the meantime
    base_snapshot = models.JSONField(null=True, blank=True)
    base_modified = models.DateTimeField(null=True, blank=True)
    remarks = models.TextField(blank=True, default='')        # last approval / rejection remarks (TL or PM)
    # the TL's approval, kept when the request moves on to the Project Manager (cleared on resubmission)
    tl_reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                    related_name='+')
    tl_decided_at = models.DateTimeField(null=True, blank=True)
    tl_remarks = models.TextField(blank=True, default='')
    revision = models.PositiveIntegerField(default=0)         # number of submissions
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    decided_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = 'mdm_material_change_request'
        ordering = ['-updated_at']
        constraints = [
            models.UniqueConstraint(fields=['item_code', 'template_id'],
                                    condition=Q(status__in=['DRAFT', 'SUBMITTED', 'PENDING_PM', 'REJECTED']),
                                    name='uq_open_change_request_per_material'),
        ]
        indexes = [
            models.Index(fields=['team', 'status', '-submitted_at'], name='mcr_team_status_idx'),
            models.Index(fields=['author', 'status'], name='mcr_author_status_idx'),
        ]

    def __str__(self):
        return f'#{self.pk} {self.item_code_id} {self.status}'


class WorkflowEvent(models.Model):
    SAVED = 'SAVED'
    SUBMITTED = 'SUBMITTED'
    RESUBMITTED = 'RESUBMITTED'
    TL_APPROVED = 'TL_APPROVED'        # TL approved: sent on to the Project Manager
    APPROVED = 'APPROVED'
    REJECTED = 'REJECTED'
    WITHDRAWN = 'WITHDRAWN'
    TEAM_CREATED = 'TEAM_CREATED'
    TEAM_UPDATED = 'TEAM_UPDATED'
    LEADER_CHANGED = 'LEADER_CHANGED'
    MEMBER_ADDED = 'MEMBER_ADDED'
    MEMBER_REMOVED = 'MEMBER_REMOVED'
    ACTION_CHOICES = [(a, a.replace('_', ' ').title()) for a in (
        SAVED, SUBMITTED, RESUBMITTED, TL_APPROVED, APPROVED, REJECTED, WITHDRAWN,
        TEAM_CREATED, TEAM_UPDATED, LEADER_CHANGED, MEMBER_ADDED, MEMBER_REMOVED)]

    request = models.ForeignKey(MaterialChangeRequest, on_delete=models.PROTECT, null=True, blank=True,
                                related_name='events')
    team = models.ForeignKey(Team, on_delete=models.PROTECT, null=True, blank=True, related_name='events')
    subject_user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                                     related_name='+')        # member added / removed, new TL
    action = models.CharField(max_length=20, choices=ACTION_CHOICES)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                              related_name='+')
    actor_username = models.CharField(max_length=150, blank=True, default='')   # kept if the user is deleted
    from_status = models.CharField(max_length=10, blank=True, default='')
    to_status = models.CharField(max_length=10, blank=True, default='')
    remarks = models.TextField(blank=True, default='')
    payload = models.JSONField(null=True, blank=True)        # the change as submitted / approved
    at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        db_table = 'mdm_workflow_event'
        ordering = ['-at', '-id']

    def __str__(self):
        return f'{self.action} by {self.actor_username} at {self.at:%Y-%m-%d %H:%M}'
