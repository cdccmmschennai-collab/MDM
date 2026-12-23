from django.contrib import admin

from .models import MaterialChangeRequest, Team, TeamMaterialClass, TeamMembership, WorkflowEvent


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ('code', 'name', 'discipline', 'assigned_only', 'leader', 'is_active')


@admin.register(TeamMaterialClass)
class TeamMaterialClassAdmin(admin.ModelAdmin):
    """Material class -> team (modifier1 empty = every modifier of the noun)."""
    list_display = ('team', 'noun', 'modifier1')
    list_filter = ('team',)
    raw_id_fields = ('noun', 'modifier1')


@admin.register(TeamMembership)
class TeamMembershipAdmin(admin.ModelAdmin):
    list_display = ('user', 'team', 'assigned_by', 'assigned_at')
    list_filter = ('team',)


@admin.register(MaterialChangeRequest)
class MaterialChangeRequestAdmin(admin.ModelAdmin):
    # status changes go through workflow/services.py (with history): read-only here
    list_display = ('id', 'item_code', 'author', 'team', 'status', 'revision', 'submitted_at', 'reviewer')
    list_filter = ('status', 'team')
    search_fields = ('item_code__material_code', 'author__username')

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False


@admin.register(WorkflowEvent)
class WorkflowEventAdmin(admin.ModelAdmin):
    list_display = ('at', 'action', 'actor_username', 'team', 'request', 'from_status', 'to_status')
    list_filter = ('action', 'team')

    def has_change_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
