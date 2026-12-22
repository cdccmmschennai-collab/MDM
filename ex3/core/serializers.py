from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q
from rest_framework import serializers

from django.utils import timezone
from rest_framework_simplejwt.settings import api_settings as jwt_settings

from core.models import LoginHistory, Page, Role, RolePermission, User


class PageMenuSerializer(serializers.ModelSerializer):
    class Meta:
        model = Page
        fields = ['name', 'route']


class PageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Page
        fields = ['id', 'name', 'route']


class RoleSerializer(serializers.ModelSerializer):
    user_count = serializers.IntegerField(read_only=True)

    class Meta:
        model = Role
        fields = ['id', 'name', 'is_admin', 'user_count']


class RolePermissionRowSerializer(serializers.Serializer):
    """One row of the permission grid: a page and its 5 flags."""
    page_id = serializers.IntegerField()
    page_name = serializers.CharField(read_only=True)
    page_route = serializers.CharField(read_only=True)
    can_view = serializers.BooleanField(default=False)
    can_create = serializers.BooleanField(default=False)
    can_edit = serializers.BooleanField(default=False)
    can_delete = serializers.BooleanField(default=False)
    can_export = serializers.BooleanField(default=False)


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, allow_blank=False,
                                     style={'input_type': 'password'})
    role_name = serializers.CharField(source='role.name', read_only=True, default=None)

    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'last_name', 'email', 'role', 'role_name', 'team',
                  'is_active', 'is_superuser', 'last_login', 'date_joined', 'password']
        read_only_fields = ['is_superuser', 'last_login', 'date_joined']

    def validate(self, attrs):
        if self.instance is None and not attrs.get('password'):
            raise serializers.ValidationError({'password': 'Password is required for a new user.'})
        if attrs.get('password'):
            user = self.instance or User(username=attrs.get('username'), email=attrs.get('email', ''))
            validate_password(attrs['password'], user)
        return attrs

    def create(self, validated_data):
        password = validated_data.pop('password')
        with transaction.atomic():
            user = User(**validated_data)
            user.set_password(password)
            user.save()
            if user.team:
                self._sync_team(user, user.team)
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        # a new role can change what the Team means (Team Leader role: leads the team, else: member of it)
        team_changed = (('team' in validated_data and validated_data['team'] != instance.team)
                        or ('role' in validated_data and validated_data['role'] != instance.role
                            and validated_data.get('team', instance.team)))
        with transaction.atomic():
            for key, value in validated_data.items():
                setattr(instance, key, value)
            if password:
                instance.set_password(password)
            instance.save()
            if team_changed:
                self._sync_team(instance, instance.team)
        return instance

    def _sync_team(self, user, label):
        """The Team is also the user's team in Team Management (workflow): it decides whose TL gets their requests."""
        from workflow.services import WorkflowError, assign_team_by_label
        request = self.context.get('request')
        try:
            assign_team_by_label(getattr(request, 'user', None), user, label)
        except WorkflowError as exc:
            raise serializers.ValidationError({'team': exc.message})


class MyAccountSerializer(serializers.ModelSerializer):
    """
    My Profile and Account Settings (profile menu): the logged-in user's own account. Role and employee information
    are read-only: only an admin maintains them.
    Changing the email (Microsoft sign-in finds the user by it) or the password needs the current password.
    """
    first_name = serializers.CharField(max_length=150)
    email = serializers.EmailField(max_length=254, required=False, allow_blank=True)
    role_name = serializers.CharField(source='role.name', read_only=True, default=None)
    discipline_name = serializers.CharField(source='discipline.discipline', read_only=True, default=None)
    phone = serializers.RegexField(r'^\+?[0-9][0-9 ()-]{5,18}$', required=False, allow_blank=True,
                                   error_messages={'invalid': 'Enter a valid phone number.'})
    reporting_manager = serializers.SerializerMethodField()
    # passwords as typed: no trimming
    current_password = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False)
    new_password = serializers.CharField(write_only=True, required=False, allow_blank=True, trim_whitespace=False)

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'role_name', 'discipline', 'discipline_name',
                  'employee_id', 'department', 'designation', 'office', 'join_date', 'personal_email', 'phone',
                  'reporting_manager', 'is_active', 'last_login', 'current_password', 'new_password']
        read_only_fields = ['username', 'employee_id', 'department', 'designation', 'office', 'join_date',
                            'is_active', 'last_login']

    def get_reporting_manager(self, user):
        """The Team Leader of the user's team (Team Management screen)."""
        membership = getattr(user, 'team_membership', None)
        leader = membership.team.leader if membership else None
        return (leader.get_full_name() or leader.username) if leader and leader != user else None

    def validate_email(self, value):
        others = User.objects.exclude(pk=self.instance.pk)
        # Microsoft sign-in also accepts the username as the address (core/microsoft_auth.py find_user)
        if value and others.filter(Q(email__iexact=value) | Q(username__iexact=value)).exists():
            raise serializers.ValidationError('This email is already used by another account.')
        return value

    def validate(self, attrs):
        current, new = attrs.pop('current_password', ''), attrs.get('new_password')
        email_changed = 'email' in attrs and attrs['email'] != self.instance.email
        if (new or email_changed) and not self.instance.check_password(current):
            raise serializers.ValidationError({'current_password': 'Current password is not correct.' if current else
                                               'Enter your current password to change the email or password.'})
        if new:
            try:
                validate_password(new, self.instance)
            except DjangoValidationError as exc:
                raise serializers.ValidationError({'new_password': list(exc.messages)})
        return attrs

    def update(self, instance, validated_data):
        new = validated_data.pop('new_password', '')
        if new:
            instance.set_password(new)
        return super().update(instance, validated_data)


class PasswordResetSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)


class AssignUsersSerializer(serializers.Serializer):
    user_ids = serializers.ListField(child=serializers.IntegerField(), allow_empty=False)


class LoginHistorySerializer(serializers.ModelSerializer):
    role_name = serializers.CharField(source='user.role.name', read_only=True, default=None)
    duration_seconds = serializers.SerializerMethodField()
    session_state = serializers.SerializerMethodField()

    class Meta:
        model = LoginHistory
        fields = ['id', 'user', 'username', 'role_name', 'status', 'login_at', 'logout_at',
                  'logout_reason', 'duration_seconds', 'session_state', 'ip_address', 'user_agent']

    @staticmethod
    def _expires_at(obj):
        return obj.login_at + jwt_settings.REFRESH_TOKEN_LIFETIME

    def get_session_state(self, obj):
        """active / logged_out / expired for successful logins, None for failed attempts."""
        if obj.status != LoginHistory.STATUS_SUCCESS:
            return None
        if obj.logout_at:
            return 'expired' if obj.logout_reason == LoginHistory.REASON_EXPIRED else 'logged_out'
        return 'expired' if timezone.now() >= self._expires_at(obj) else 'active'

    def get_duration_seconds(self, obj):
        if obj.status != LoginHistory.STATUS_SUCCESS:
            return None
        end = obj.logout_at or min(timezone.now(), self._expires_at(obj))
        return int((end - obj.login_at).total_seconds())
