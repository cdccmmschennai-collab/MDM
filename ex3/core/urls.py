from django.urls import path
from rest_framework.routers import SimpleRouter

from core.views import (
    LoginHistoryViewSet, LoginView, LogoutView, MeView, MicrosoftLoginView, MyAccountView, MyLoginHistoryView,
    PageViewSet, ProjectCodeView, RefreshView, RoleViewSet, UserMenuView, UserViewSet,
)

# Under /api/ so PagePermission's URL-segment fallback still sees the screen name second
router = SimpleRouter()
router.register(r'api/users', UserViewSet, basename='users')
router.register(r'api/roles', RoleViewSet, basename='roles')
router.register(r'api/pages', PageViewSet, basename='pages')
router.register(r'api/login-history', LoginHistoryViewSet, basename='login-history')

urlpatterns = [
    path('api/token/', LoginView.as_view(), name='token_obtain_pair'),
    path('api/token/refresh/', RefreshView.as_view(), name='token_refresh'),
    path('api/auth/microsoft/', MicrosoftLoginView.as_view(), name='microsoft_login'),
    path('api/logout/', LogoutView.as_view(), name='logout'),
    path('api/user-menu/', UserMenuView.as_view(), name='user-menu'),
    path('api/project-code/', ProjectCodeView.as_view(), name='project-code'),
    path('api/me/', MeView.as_view(), name='me'),
    path('api/my-account/', MyAccountView.as_view(), name='my-account'),
    path('api/my-login-history/', MyLoginHistoryView.as_view(), name='my-login-history'),
]

urlpatterns += router.urls
