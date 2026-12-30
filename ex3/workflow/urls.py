from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import (
    ClassAssignmentView, DailyProductionView, EnrichmentPendingView, HistoryView, MaterialsView, MyRequestsView, MyWorkSummaryView, NotificationsView, OpenRequestView, RequestActionView, RequestDetailView, SaveRequestView,
    PMRequestsView, PMSummaryView, TeamViewSet, TLRequestsView, TLSummaryView, UserHistoryView, UserTargetsView, WeeklyProductionView, WorkAnalysisView, WorkflowMeView,
)

router = SimpleRouter()
router.register(r'teams', TeamViewSet, basename='workflow-teams')

urlpatterns = [
    path('me/', WorkflowMeView.as_view()),
    path('my-requests/', MyRequestsView.as_view()),
    path('my-work/summary/', MyWorkSummaryView.as_view()),
    path('my-work/pending/', EnrichmentPendingView.as_view()),
    path('my-work/daily-production/', DailyProductionView.as_view()),
    path('my-work/weekly-production/', WeeklyProductionView.as_view()),
    path('my-work/analysis/', WorkAnalysisView.as_view()),
    path('my-work/analysis/<str:category>/', WorkAnalysisView.as_view()),
    path('materials/', MaterialsView.as_view()),
    path('requests/open/', OpenRequestView.as_view()),
    path('requests/save/', SaveRequestView.as_view()),
    path('requests/<int:pk>/', RequestDetailView.as_view()),
    path('requests/<int:pk>/<str:verb>/', RequestActionView.as_view()),
    path('tl/summary/', TLSummaryView.as_view()),
    path('tl/requests/', TLRequestsView.as_view()),
    path('notifications/', NotificationsView.as_view()),
    path('pm/summary/', PMSummaryView.as_view()),
    path('pm/requests/', PMRequestsView.as_view()),
    path('class-assignment/', ClassAssignmentView.as_view()),
    path('class-assignment/<int:pk>/', ClassAssignmentView.as_view()),
    path('class-assignment/<str:action_name>/', ClassAssignmentView.as_view()),
    path('history/', HistoryView.as_view()),
    path('history/export/', HistoryView.as_view(), {'export': True}),
    path('user-targets/', UserTargetsView.as_view()),
    path('user-history/', UserHistoryView.as_view()),
    path('user-history/<int:user_id>/', UserHistoryView.as_view()),
] + router.urls
