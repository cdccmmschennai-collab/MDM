from rest_framework import serializers

from .models import MaterialChangeRequest, Team, WorkflowEvent
from .services import display_name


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
    material_code = serializers.CharField(source='item_code_id')
    material_name = serializers.SerializerMethodField()
    current_material_name = serializers.SerializerMethodField()
    team_code = serializers.CharField(source='team.code', default=None)
    reviewer_name = serializers.SerializerMethodField()
    status_label = serializers.CharField(source='get_status_display')
    selection = serializers.SerializerMethodField()

    class Meta:
        model = MaterialChangeRequest
        fields = ['id', 'employee_name', 'material_code', 'material_name', 'current_material_name', 'template_id',
                  'team_code', 'status', 'status_label', 'revision', 'submitted_at', 'decided_at', 'reviewer_name',
                  'remarks', 'created_at', 'updated_at', 'selection']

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


class EventSerializer(serializers.ModelSerializer):
    action_label = serializers.CharField(source='get_action_display')
    actor_name = serializers.SerializerMethodField()
    subject_name = serializers.SerializerMethodField()
    team_code = serializers.CharField(source='team.code', default=None)
    material_code = serializers.CharField(source='request.item_code_id', default=None)

    class Meta:
        model = WorkflowEvent
        fields = ['id', 'request', 'material_code', 'team_code', 'action', 'action_label', 'actor_name',
                  'subject_name', 'from_status', 'to_status', 'remarks', 'at']

    def get_actor_name(self, obj):
        return display_name(obj.actor) or obj.actor_username

    def get_subject_name(self, obj):
        return display_name(obj.subject_user)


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
