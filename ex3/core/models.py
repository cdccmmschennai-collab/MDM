from django.contrib.auth.models import AbstractUser, Group, Permission
from django.db import models

# Role model
class Role(models.Model):
    name = models.CharField(max_length=50, unique=True)
    # Admin roles get full access to every screen regardless of RolePermission rows
    is_admin = models.BooleanField(default=False)

    def __str__(self):
        return self.name

# Page model
class Page(models.Model):
    name = models.CharField(max_length=50, unique=True)
    route = models.CharField(max_length=100, blank=True, null=True)

    def __str__(self):
        return self.name

# Permission model
class RolePermission(models.Model):
    role = models.ForeignKey(Role, on_delete=models.CASCADE)
    page = models.ForeignKey(Page, on_delete=models.CASCADE)
    can_view = models.BooleanField(default=False)
    can_create = models.BooleanField(default=False)
    can_edit = models.BooleanField(default=False)
    can_delete = models.BooleanField(default=False)
    can_export = models.BooleanField(default=False)

    class Meta:
        unique_together = ('role', 'page')

    def __str__(self):
        return f"{self.role.name} - {self.page.name}"

# Custom User model
class User(AbstractUser):
    role = models.ForeignKey(Role, on_delete=models.SET_NULL, null=True, blank=True)
    # set by the user in Settings (profile menu); information only, it gives no rights
    discipline = models.ForeignKey('library.DisciplineMaster', on_delete=models.SET_NULL, null=True, blank=True,
                                   related_name='+')
    # My Profile (profile menu). Business identity: maintained by an admin (Django admin, Users), read-only for the user
    employee_id = models.CharField(max_length=30, unique=True, null=True, blank=True)
    department = models.CharField(max_length=100, blank=True)
    designation = models.CharField(max_length=100, blank=True)
    office = models.CharField(max_length=100, blank=True)
    join_date = models.DateField(null=True, blank=True)
    # ... and contact details the user keeps up to date (Account Settings)
    personal_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    # Engineering team, set by an admin in User Management; information only, it gives no rights. Not the same as
    # the Team Leader teams of the workflow app (workflow.Team, reached by user.team_membership).
    TEAM_CHOICES = [
        ('Mechanical', 'Mechanical'),
        ('Electrical', 'Electrical'),
        ('Instrument', 'Instrument'),
    ]
    team = models.CharField(max_length=20, choices=TEAM_CHOICES, blank=True, default='')

    def has_permission(self, page_name, action):
        """Check if user has specific permission"""
        if self.is_superuser or (self.role and self.role.is_admin):
            return True
        if not self.role:
            return False
        try:
            perm = RolePermission.objects.get(role=self.role, page__name=page_name)
        except RolePermission.DoesNotExist:
            return False

        action_map = {
            "view": perm.can_view,
            "create": perm.can_create,
            "edit": perm.can_edit,
            "delete": perm.can_delete,
            "export": perm.can_export,
        }
        return action_map.get(action, False)



# Login / logout audit trail: one row per login attempt (a successful one is a session)
class LoginHistory(models.Model):
    STATUS_SUCCESS = 'success'
    STATUS_FAILED = 'failed'
    STATUS_CHOICES = [(STATUS_SUCCESS, 'Success'), (STATUS_FAILED, 'Failed')]

    REASON_MANUAL = 'manual'
    REASON_EXPIRED = 'expired'
    REASON_CHOICES = [(REASON_MANUAL, 'Manual'), (REASON_EXPIRED, 'Expired')]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name='login_history')
    username = models.CharField(max_length=150)  # as typed; kept for failed / deleted users
    status = models.CharField(max_length=10, choices=STATUS_CHOICES)
    session_id = models.UUIDField(unique=True, null=True, blank=True)  # JWT "sid" claim
    login_at = models.DateTimeField(auto_now_add=True)
    logout_at = models.DateTimeField(null=True, blank=True)
    # last request of the session (core/auth.py); the end of a session whose user never clicked Logout
    last_seen_at = models.DateTimeField(null=True, blank=True)
    logout_reason = models.CharField(max_length=10, choices=REASON_CHOICES, blank=True)
    # project opened in this session (second step of the login, core/project_rules.py)
    project_code = models.CharField(max_length=8, null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-login_at']
        indexes = [models.Index(fields=['user', 'login_at'])]
        verbose_name_plural = 'login history'

    def __str__(self):
        return f"{self.username} {self.status} {self.login_at:%Y-%m-%d %H:%M}"
