from django.contrib.auth.password_validation import validate_password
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
        fields = ['id', 'username', 'first_name', 'last_name', 'email', 'role', 'role_name',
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
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop('password', None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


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
