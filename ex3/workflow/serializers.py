from rest_framework import serializers

from core.permissions import user_is_admin

from .models import MaterialChangeRequest, Team, TLNotification, WorkflowEvent
from .services import MATERIAL_STATUS, display_name, is_project_manager


class UserBriefMixin:
    @staticmethod
    def brief(user):
        if not user:
            return None
        return {'id': user.id, 'username': user.username, 'name': display_name(user)}


class TeamSerializer(UserBriefMixin, serializers.ModelSerializer):
    leader = serializers.SerializerMethodField()
    members = serializers.SerializerMethodField()
    pending_count = serializers.IntegerField(read_only=True, default=0)

    class Meta:
        model = Team
        fields = ['id', 'code', 'name', 'is_active', 'leader', 'members', 'pending_count']

    def get_leader(self, obj):
        return self.brief(obj.leader)

    def get_members(self, obj):
        return [self.brief(m.user) for m in obj.memberships.all()]


class RequestListSerializer(UserBriefMixin, serializers.ModelSerializer):
    """One row of the TL dashboard / My Requests."""
    employee_name = serializers.SerializerMethodField()
    material_code = serializers.CharField()
    material_name = serializers.SerializerMethodField()
    current_material_name = serializers.SerializerMethodField()
    team_code = serializers.CharField(source='team.code', default=None)
    reviewer_name = serializers.SerializerMethodField()
    tl_reviewer_name = serializers.SerializerMethodField()
    status_label = serializers.CharField(source='get_status_display')
    selection = serializers.SerializerMethodField()

    class Meta:
        model = MaterialChangeRequest
        fields = ['id', 'employee_name', 'material_code', 'material_name', 'current_material_name', 'template_id',
                  'team_code', 'status', 'status_label', 'revision', 'submitted_at', 'decided_at', 'reviewer_name',
                  'remarks', 'created_at', 'updated_at', 'selection',
                  'tl_reviewer_name', 'tl_decided_at', 'tl_remarks']

    def to_representation(self, obj):
        data = super().to_representation(obj)
        if obj.project_material_id:             # Project 1101
            data['project_material'] = obj.project_material_id
            data['class_name'] = obj.payload['enriched_data']['class_name']
        return data

    def get_selection(self, obj):
        """Noun / Modifier 1-3 of the change: opens the material in Material Enrichment Update."""
        e = (obj.payload or {}).get('enriched_data') or {}
        return {k: e.get(k) for k in ('noun', 'modifier1', 'modifier2', 'modifier3')}

    def get_employee_name(self, obj):
        return display_name(obj.author)

    def get_material_name(self, obj):
        """Short description as proposed in the change (falls back to the material's current one)."""
        proposed = ((obj.payload or {}).get('enriched_data') or {}).get('short_desc')
        return (proposed or '').strip() or self.get_current_material_name(obj)

    def get_current_material_name(self, obj):
        return obj.item_code.short_desc if obj.item_code_id and obj.item_code else ''

    def get_reviewer_name(self, obj):
        return display_name(obj.reviewer)

    def get_tl_reviewer_name(self, obj):
        return display_name(obj.tl_reviewer)


class MyRequestSerializer(RequestListSerializer):
    """One row of the employee's own lists: also the role of the person who approved / returned the request."""
    reviewer_role = serializers.SerializerMethodField()

    class Meta(RequestListSerializer.Meta):
        fields = RequestListSerializer.Meta.fields + ['reviewer_role']

    def get_reviewer_role(self, obj):
        user = obj.reviewer
        if not user:
            return ''
        if user_is_admin(user):
            return user.role.name if user.role else 'Admin'
        if obj.tl_decided_at and is_project_manager(user) and user.id != obj.tl_reviewer_id:
            return 'Project Manager'
        # besides admins and the Project Manager only the team's leader can decide (services.can_review)
        return f'Team Leader ({obj.team.code})' if obj.team else 'Team Leader'


class MaterialRowSerializer(serializers.Serializer):
    """One material of All Materials / the duplicate check (rows of services.materials)."""
    material_code = serializers.CharField()
    short_desc = serializers.SerializerMethodField()
    class_name = serializers.SerializerMethodField()
    uom = serializers.CharField(source='uom.uom_code')
    discipline = serializers.CharField(source='discipline.discipline')
    company_code = serializers.CharField()
    status = serializers.CharField(source='workflow_status')
    status_label = serializers.SerializerMethodField()
    selection = serializers.SerializerMethodField()

    def get_short_desc(self, obj):
        """Enriched description when there is one, else the client's."""
        return obj.enriched_desc or obj.short_desc

    def get_class_name(self, obj):
        t = obj.classification_template
        if not t:
            return ''
        return ' '.join([t.noun.noun_name] + [m.modifier_name for m in (t.modifier1, t.modifier2, t.modifier3) if m])

    def get_status_label(self, obj):
        return MATERIAL_STATUS[obj.workflow_status]

    def get_selection(self, obj):
        """Same shape as RequestListSerializer.selection: opens the material in Material Enrichment Update."""
        t = obj.classification_template
        return {'noun': t.noun_id if t else None, 'modifier1': t.modifier1_id if t else None,
                'modifier2': t.modifier2_id if t else None, 'modifier3': t.modifier3_id if t else None}


class EventSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source='get_action_display')
    actor_name = serializers.SerializerMethodField()
    subject_name = serializers.SerializerMethodField()
    team_code = serializers.CharField(source='team.code', default=None)
    material_code = serializers.CharField(source='request.material_code', default=None)

    class Meta:
        model = WorkflowEvent
        fields = ['id', 'request', 'material_code', 'team_code', 'action', 'action_label', 'actor_name',
                  'subject_name', 'from_status', 'to_status', 'remarks', 'at']

    def get_actor_name(self, obj):
        return display_name(obj.actor) or obj.actor_username

    def get_subject_name(self, obj):
        return display_name(obj.subject_user)


class DailyProductionRowSerializer(RequestListSerializer):
    """One material the user worked on that day (services.daily_production); class_name is added by the view."""
    worked_at = serializers.DateTimeField()

    class Meta(RequestListSerializer.Meta):
        fields = ['id', 'material_code', 'material_name', 'template_id', 'worked_at', 'status', 'status_label']


class TLNotificationSerializer(serializers.ModelSerializer):
    """PM rejection as shown to the TL: Material Code and rejection notes only (id / is_read: to mark it read)."""
    material_code = serializers.CharField(source='request.material_code')

    class Meta:
        model = TLNotification
        fields = ['id', 'material_code', 'rejection_notes', 'is_read']


class RequestDetailSerializer(RequestListSerializer):
    author = serializers.SerializerMethodField()
    payload = serializers.JSONField()
    events = serializers.SerializerMethodField()

    class Meta(RequestListSerializer.Meta):
        fields = RequestListSerializer.Meta.fields + ['author', 'payload', 'base_modified', 'events']

    def get_author(self, obj):
        return self.brief(obj.author)

    def get_events(self, obj):
        events = obj.events.select_related('actor', 'subject_user', 'team', 'request').order_by('at', 'id')
        return EventSerializer(events, many=True).data
