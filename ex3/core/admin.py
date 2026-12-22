from django.contrib import admin, messages


from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import LoginHistory, User, Role, Page, RolePermission

# Inline permissions for Role
class RolePermissionInline(admin.TabularInline):
    model = RolePermission
    extra = 1
    template = 'admin/edit_inline/custom_tabular.html'

    class Media:
        css = {
            'all': ('admin/css/custom_admin.css',)  # path relative to static/
        }

@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    inlines = [RolePermissionInline]
    list_display = ('name', 'is_admin')

@admin.register(Page)
class PageAdmin(admin.ModelAdmin):
    list_display = ('name', 'route')

@admin.register(User)
class UserAdmin(BaseUserAdmin):
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Personal info', {'fields': ('first_name', 'last_name', 'email')}),
        ('Employee information', {'fields': ('employee_id', 'department', 'designation', 'office', 'join_date',
                                             'personal_email', 'phone', 'team')}),
        ('Permissions', {'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions', 'role')}),
        ('Important dates', {'fields': ('last_login', 'date_joined')}),
    )

    list_display = ('username', 'email', 'role', 'is_staff', 'is_superuser')
    list_filter = ('is_staff', 'is_superuser', 'is_active', 'role')
    search_fields = ('username', 'email')

    def save_model(self, request, obj, form, change):
        """Team is also the user's team in Team Management (workflow), as in User Management."""
        super().save_model(request, obj, form, change)
        if 'team' in form.changed_data or ('role' in form.changed_data and obj.team):
            from workflow.services import WorkflowError, assign_team_by_label
            try:
                assign_team_by_label(request.user, obj, obj.team)
            except WorkflowError as exc:
                obj.team = form.initial.get('team', '') or ''
                obj.save(update_fields=['team'])
                self.message_user(request, f'Team not changed: {exc.message}', level=messages.ERROR)


@admin.register(LoginHistory)
class LoginHistoryAdmin(admin.ModelAdmin):
    """Read-only audit trail."""
    list_display = ('username', 'status', 'login_at', 'logout_at', 'logout_reason', 'ip_address')
    list_filter = ('status', 'logout_reason', 'login_at')
    search_fields = ('username', 'ip_address')

    def get_readonly_fields(self, request, obj=None):
        return [f.name for f in LoginHistory._meta.fields]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
