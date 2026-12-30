"""
API of the material change workflow, under /api/workflow/.

Employee   GET  me/                                  workflow mode of the logged-in user (+ team, TL)
           GET  my-requests/?status=                 own requests (drafts are visible to their author only)
           GET  my-work/summary/                     own requests by status (My Work cards, My Status)
           GET  my-work/pending/                     materials still to be worked on (Enrichment Queue card)
           GET  my-work/daily-production/?date=      materials worked on that day, completed count against the target
           GET  my-work/weekly-production/           this week's completed count against the target, per day
           GET  my-work/analysis/                    counts of the four analysis containers (work_analysis.py)
           GET  my-work/analysis/<category>/?date=&status=&page=&page_size=   one container: figures and records
           GET  materials/?search=&part_number=&status=   all materials + status (All Materials, duplicate check)
           GET  requests/open/?item_code=&template_id=   own open request for a material (+ who else has one)
           POST requests/save/   {enriched_data, enriched_mf_data, isenrichedCompleted, submit}
           POST requests/<id>/submit/ | withdraw/
TL         GET  tl/summary/                          counts for the dashboard tiles / menu badge
           GET  tl/requests/?status=&team=&search=&from=&to=&page=&page_size=
           POST requests/<id>/approve/ {remarks, force} | reject/ {remarks}   (approve = send on to the PM)
PM         GET  pm/summary/, pm/requests/?...         as the TL ones, for requests the TL approved (all teams)
           POST requests/<id>/approve/ | reject/      approve = write the material record
TL         GET  notifications/                       own notifications: materials the PM rejected (code + notes)
           POST notifications/ {ids}                 mark them read
All        GET  requests/<id>/                       detail + diff + history (only requests the user may see)
Admin      teams/ (list, create, update), teams/<id>/leader/, teams/<id>/members/, teams/users/
Admin, TL, PM  GET  history/?team=&action=&item_code=&user=&from=&to=   (+ history/export/)
               GET  user-history/?user=&target=completed|not_completed&from=&to=&page=&page_size=   per user and day
               GET  user-history/<user id>/?date=   that day's row and activities (user_history.py)
Admin, TL      GET  user-targets/                    users whose daily target may be set, with today's target
               POST user-targets/ {user_ids, target, date}   their target from that date on (daily_targets.py)

Sessions of Project 1101 get its own materials and requests in the same format (project_work.py, project_materials.py),
from the calls listed in core/auth.py (AUTO_PROJECT_WORKFLOW) only.
"""
from datetime import timedelta
from io import BytesIO

from django.db.models import Count, Prefetch, Q, Window
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from openpyxl import Workbook
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from core.models import User
from core.permissions import PagePermission, user_is_admin
from core.project_rules import is_auto_project
from library.models import ItemSource

from . import assignments, daily_targets, project_materials, project_work, services, user_history, weekly_production, work_analysis
from .diff import build_diff
from .models import MaterialChangeRequest as MCR, Team, TeamMembership, TLNotification, WorkflowEvent
from .permissions import CanEditMaterials, CanManageTeams, IsProjectManagerOrAdmin, IsReviewer, IsTeamLeaderOrAdmin
from .serializers import (DailyProductionRowSerializer, EventSerializer, MaterialRowSerializer, MyRequestSerializer, RequestDetailSerializer, RequestListSerializer, TeamSerializer,
                          TLNotificationSerializer)

DECIDED_WINDOW_DAYS = 30      # Approved / Rejected tabs: last 30 days unless a date range is given
MAX_PAGE_SIZE = 200


def error(exc):
    return Response({'error': exc.message, 'code': exc.code}, status=exc.status)


def paginate(request, qs, serializer_class, count_in_query=False):
    """count_in_query: total read with the rows (one scan instead of two) - for slow filters with few matches."""
    try:
        page = max(1, int(request.query_params.get('page', 1)))
        size = min(MAX_PAGE_SIZE, max(1, int(request.query_params.get('page_size', 25))))
    except ValueError:
        page, size = 1, 25
    if count_in_query:
        rows = list(qs.annotate(total_rows=Window(Count('*')))[(page - 1) * size: page * size])
        count = rows[0].total_rows if rows else (qs.count() if page > 1 else 0)
    else:
        count = qs.count()
        rows = qs[(page - 1) * size: page * size]
    return Response({'count': count, 'page': page, 'page_size': size,
                     'results': serializer_class(rows, many=True).data})


def search_requests(qs, text, auto):
    """Search box of TL / PM Approvals: Material Code, description or employee."""
    material = 'project_material' if auto else 'item_code'
    return qs.filter(Q(**{f'{material}__material_code__icontains': text}) | Q(**{f'{material}__short_desc__icontains': text})
                     | Q(author__username__icontains=text) | Q(author__first_name__icontains=text)
                     | Q(author__last_name__icontains=text))


def date_range(qs, request, field):
    date_from = parse_date(request.query_params.get('from') or '')
    date_to = parse_date(request.query_params.get('to') or '')
    if date_from:
        qs = qs.filter(**{f'{field}__date__gte': date_from})
    if date_to:
        qs = qs.filter(**{f'{field}__date__lte': date_to})
    return qs, bool(date_from or date_to)


def team_brief(team):
    if not team:
        return None
    return {'id': team.id, 'code': team.code, 'name': team.name,
            'leader': {'id': team.leader.id, 'name': services.display_name(team.leader)} if team.leader else None}


# ---------------------------------------------------------------- employee

class WorkflowMeView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        led = list(services.led_teams(user))
        return Response({
            'enforced': services.enforced(),
            # 'request' = Save / Submit go to the TL; 'direct' = saves write the material record as before
            'mode': 'request' if services.uses_requests(user) else 'direct',
            'is_admin': user_is_admin(user),
            'is_team_leader': bool(led),
            'is_project_manager': services.is_project_manager(user),
            'led_teams': [{'id': t.id, 'code': t.code, 'name': t.name} for t in led],
            'team': team_brief(services.user_team(user)),
        })


class MyRequestsView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        qs = (services.of_project(MCR.objects).select_related('author', 'team', 'reviewer__role', 'item_code')
              .filter(author=request.user))
        order = '-updated_at'
        st = (request.query_params.get('status') or '').upper()
        if st == 'OPEN':
            qs = qs.filter(status__in=MCR.OPEN)
        elif st == 'SENT':           # Submitted Items: submitted ones with whatever was decided, latest first
            qs = qs.filter(status__in=(MCR.SUBMITTED, MCR.PENDING_PM, MCR.APPROVED, MCR.REJECTED))
            order = '-submitted_at'
        elif st in dict(MCR.STATUS_CHOICES):
            qs = qs.filter(status=st)
        return paginate(request, qs.order_by(order, '-id'), MyRequestSerializer)


class MyWorkSummaryView(APIView):
    """The user's own requests by status (My Work cards and My Status), and the number of materials."""
    permission_classes = [PagePermission]
    page_route = 'my-work'

    def get(self, request):
        if is_auto_project(request):
            return Response(project_work.summary(request.user))
        counts = services.of_project(MCR.objects).filter(author=request.user).aggregate(
            drafts=Count('id', filter=Q(status=MCR.DRAFT)),
            # waiting for the PM is still waiting for approval for the employee
            submitted=Count('id', filter=Q(status__in=(MCR.SUBMITTED, MCR.PENDING_PM))),
            returned=Count('id', filter=Q(status=MCR.REJECTED)),
            completed=Count('id', filter=Q(status=MCR.APPROVED)))
        # withdrawn requests were discarded by the user: not counted
        # materials: those the user may see (team members and TLs: their team's classes, as All Materials lists)
        materials = services.restrict_materials(ItemSource.objects.all(), request.user)
        return Response({**counts, 'total': sum(counts.values()), 'materials': materials.count()})


class EnrichmentPendingView(APIView):
    """Count of the Enrichment Queue card. Not part of the summary: over all materials it takes some seconds."""
    permission_classes = [PagePermission]
    page_route = 'my-work'

    def get(self, request):
        return Response({'pending': assignments.pending_count(request.user)})


class DailyProductionView(APIView):
    """Daily Production: the user's own work on one day (default today) against the daily target."""
    permission_classes = [PagePermission]
    page_route = 'my-work'

    def get(self, request):
        raw = request.query_params.get('date')
        try:
            day = parse_date(raw) if raw else timezone.now().date()
        except ValueError:          # well formed but not a date (2026-02-31)
            day = None
        if day is None:
            return Response({'error': 'date must be YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
        if is_auto_project(request):
            return Response(project_work.daily_production(request.user, day))
        requests, completed = services.daily_production(request.user, day)
        rows = DailyProductionRowSerializer(requests, many=True).data
        names = assignments.class_names({r['template_id'] for r in rows})
        for r in rows:
            r['class_name'] = names.get(r['template_id'], '')
        target = daily_targets.target_for(request.user, day)
        return Response({'date': day, 'target': target, 'worked': len(rows), 'completed': completed,
                         'percent': round(completed * 100 / target), 'results': rows})


class WeeklyProductionView(APIView):
    """Weekly Production Summary: the user's own production per day of the current week, in the open project."""
    permission_classes = [PagePermission]
    page_route = 'my-work'

    def get(self, request):
        return Response(weekly_production.weekly_production(
            request.user, timezone.now().date(), is_auto_project(request)))


class WorkAnalysisView(APIView):
    """The analysis containers of My Work (work_analysis.py): the user's own work. Without a category: the counts of all
    of them. date: one day, default all dates."""
    permission_classes = [PagePermission]
    page_route = 'my-work'

    def get(self, request, category=None):
        auto = is_auto_project(request)
        if category is None:
            return Response((project_work.analysis_summary if auto else work_analysis.summary)(request.user))
        if category not in work_analysis.CATEGORIES:
            return Response({'error': 'Unknown container.'}, status=status.HTTP_404_NOT_FOUND)
        params = request.query_params
        day = None
        if params.get('date'):
            try:
                day = parse_date(params['date'])
            except ValueError:      # well formed but not a date (2026-02-31)
                pass
            if day is None:
                return Response({'error': 'date must be YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            page = max(1, int(params.get('page', 1)))
            size = min(MAX_PAGE_SIZE, max(1, int(params.get('page_size', 25))))
        except ValueError:
            page, size = 1, 25
        analysis = project_work.analysis if auto else work_analysis.analysis
        return Response(analysis(request.user, category, day, params.get('status', ''), page, size))


class MaterialsView(APIView):
    """All materials with their current status (All Materials screen and the New Material Request duplicate check)."""
    permission_classes = [PagePermission]
    page_route = ['all-materials', 'new-material-request']

    def get(self, request):
        params = request.query_params
        search, part_number = params.get('search', '').strip(), params.get('part_number', '').strip()
        qs = services.materials(request.user, search=search, part_number=part_number,
                                status=(params.get('status') or '').upper())
        return paginate(request, qs, MaterialRowSerializer, count_in_query=bool(search or part_number))


class OpenRequestView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        item_code = (request.query_params.get('item_code') or '').strip()
        try:
            template_id = int(request.query_params.get('template_id') or '')
        except ValueError:
            return Response({'error': 'item_code and template_id are required'}, status=status.HTTP_400_BAD_REQUEST)
        mine, other = services.open_request_for(request.user, item_code, template_id)
        return Response({
            'request': RequestDetailSerializer(mine).data if mine else None,
            'other': {'id': other.id, 'author': services.display_name(other.author), 'status': other.status,
                      'status_label': other.get_status_display()} if other else None,
        })


class SaveRequestView(APIView):
    permission_classes = [CanEditMaterials]

    def post(self, request):
        try:
            req = services.save_draft(request.user, request.data, submit=bool(request.data.get('submit')))
        except services.WorkflowError as exc:
            return error(exc)
        return Response(RequestListSerializer(req).data, status=status.HTTP_200_OK)


# ---------------------------------------------------------------- one request

class RequestDetailView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request, pk):
        req = get_object_or_404(services.visible_requests(request.user, is_auto_project(request)), pk=pk)
        data = RequestDetailSerializer(req).data
        reviewer = services.can_review(request.user, req) and (
            req.author_id != request.user.id or user_is_admin(request.user))
        data.update({
            'diff': project_materials.build_diff(req) if req.project_material_id else build_diff(req),
            'stale': req.status in (MCR.SUBMITTED, MCR.PENDING_PM) and services.is_stale(req),
            'can_review': bool(reviewer and req.status in (MCR.SUBMITTED, MCR.PENDING_PM)),
            'is_author': req.author_id == request.user.id,
        })
        return Response(data)


class RequestActionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request, pk, verb):
        user, data, auto = request.user, request.data, is_auto_project(request)
        try:
            if verb == 'submit':
                if not CanEditMaterials().has_permission(request, self):
                    return Response({'error': CanEditMaterials.message}, status=status.HTTP_403_FORBIDDEN)
                req = services.submit(user, pk)
            elif verb == 'withdraw':
                req = services.withdraw(user, pk)
            elif verb in ('approve', 'reject'):
                if not IsReviewer().has_permission(request, self):
                    return Response({'error': 'Request not found.'}, status=status.HTTP_404_NOT_FOUND)
                if verb == 'approve':
                    req = services.approve(user, pk, remarks=(data.get('remarks') or '').strip(),
                                           force=bool(data.get('force')), auto=auto)
                else:
                    req = services.reject(user, pk, data.get('remarks'), auto=auto)
            else:
                return Response({'error': 'Unknown action'}, status=status.HTTP_404_NOT_FOUND)
        except services.WorkflowError as exc:
            return error(exc)
        return Response(RequestListSerializer(req).data)


# ---------------------------------------------------------------- TL dashboard

class TLSummaryView(APIView):
    permission_classes = [IsTeamLeaderOrAdmin]

    def get(self, request):
        qs = services.tl_requests(request.user, is_auto_project(request))
        since = timezone.now() - timedelta(days=DECIDED_WINDOW_DAYS)
        counts = qs.aggregate(
            pending=Count('id', filter=Q(status=MCR.SUBMITTED)),
            with_pm=Count('id', filter=Q(status=MCR.PENDING_PM)),
            approved=Count('id', filter=Q(status=MCR.APPROVED, decided_at__gte=since)),
            rejected=Count('id', filter=Q(status=MCR.REJECTED)),
        )
        teams = Team.objects.filter(is_active=True) if user_is_admin(request.user) else services.led_teams(request.user)
        latest = qs.filter(status=MCR.SUBMITTED).order_by('-submitted_at').values_list('submitted_at', flat=True).first()
        return Response({
            **counts,
            'latest_submitted_at': latest,
            'window_days': DECIDED_WINDOW_DAYS,
            'teams': [team_brief(t) for t in teams.select_related('leader')],
        })


class TLRequestsView(APIView):
    permission_classes = [IsTeamLeaderOrAdmin]

    def get(self, request):
        params, auto = request.query_params, is_auto_project(request)
        qs = services.tl_requests(request.user, auto)
        st = (params.get('status') or MCR.SUBMITTED).upper()
        if st != 'ALL':
            qs = qs.filter(status=st)
        if (params.get('team') or '').isdigit():
            qs = qs.filter(team_id=params['team'])
        search = (params.get('search') or '').strip()
        if search:
            qs = search_requests(qs, search, auto)
        qs, ranged = date_range(qs, request, 'submitted_at')
        # finished requests: last DECIDED_WINDOW_DAYS days unless a date range is given
        # (Pending and Rejected are still open, so they are always shown in full)
        since = timezone.now() - timedelta(days=DECIDED_WINDOW_DAYS)
        if not ranged and st == MCR.APPROVED:
            qs = qs.filter(decided_at__gte=since)
        elif not ranged and st == MCR.WITHDRAWN:
            qs = qs.filter(updated_at__gte=since)
        order = 'submitted_at' if st == MCR.SUBMITTED else '-submitted_at'     # pending: oldest first
        response = paginate(request, qs.order_by(order, 'id'), RequestListSerializer)
        if auto:                        # Project 1101: the class is part of the request
            return response
        # Class column: one query for the whole page
        rows = response.data['results']
        names = assignments.class_names({r['template_id'] for r in rows})
        for r in rows:
            r['class_name'] = names.get(r['template_id'], '')
        return response


class NotificationsView(APIView):
    """The logged-in user's own notifications (PM rejections of their team's materials), latest first."""
    permission_classes = [IsAuthenticated]
    MAX_ROWS = 50

    @staticmethod
    def _own(request):
        auto = is_auto_project(request)
        return services.of_project(TLNotification.objects.filter(recipient=request.user), auto, 'request__').select_related(
            'request__project_material' if auto else 'request')

    def get(self, request):
        own = self._own(request)
        return Response({
            'is_team_leader': services.is_team_leader(request.user),
            'unread': own.filter(is_read=False).count(),
            'results': TLNotificationSerializer(own[:self.MAX_ROWS], many=True).data,
        })

    def post(self, request):
        ids = request.data.get('ids')
        if not isinstance(ids, list) or not all(type(i) is int for i in ids):
            return Response({'error': 'ids must be a list of notification ids.'}, status=status.HTTP_400_BAD_REQUEST)
        own = self._own(request)
        own.filter(id__in=ids).update(is_read=True)
        return Response({'unread': own.filter(is_read=False).count()})


# ---------------------------------------------------------------- PM dashboard (requests the TL approved)

class PMSummaryView(APIView):
    permission_classes = [IsProjectManagerOrAdmin]

    def get(self, request):
        qs = services.pm_requests(request.user, is_auto_project(request))
        since = timezone.now() - timedelta(days=DECIDED_WINDOW_DAYS)
        counts = qs.aggregate(
            pending=Count('id', filter=Q(status=MCR.PENDING_PM)),
            approved=Count('id', filter=Q(status=MCR.APPROVED, decided_at__gte=since)),
            rejected=Count('id', filter=Q(status=MCR.REJECTED)),
        )
        latest = (qs.filter(status=MCR.PENDING_PM).order_by('-tl_decided_at')
                  .values_list('tl_decided_at', flat=True).first())
        teams = Team.objects.filter(is_active=True).select_related('leader')
        return Response({**counts, 'latest_submitted_at': latest, 'window_days': DECIDED_WINDOW_DAYS,
                         'teams': [team_brief(t) for t in teams]})


class PMRequestsView(APIView):
    permission_classes = [IsProjectManagerOrAdmin]

    def get(self, request):
        params, auto = request.query_params, is_auto_project(request)
        qs = services.pm_requests(request.user, auto)
        st = (params.get('status') or MCR.PENDING_PM).upper()
        if st != 'ALL':
            qs = qs.filter(status=st)
        if (params.get('team') or '').isdigit():
            qs = qs.filter(team_id=params['team'])
        search = (params.get('search') or '').strip()
        if search:
            qs = search_requests(qs, search, auto)
        qs, ranged = date_range(qs, request, 'tl_decided_at')
        if not ranged and st == MCR.APPROVED:
            qs = qs.filter(decided_at__gte=timezone.now() - timedelta(days=DECIDED_WINDOW_DAYS))
        order = 'tl_decided_at' if st == MCR.PENDING_PM else '-tl_decided_at'     # pending: oldest first
        return paginate(request, qs.order_by(order, 'id'), RequestListSerializer)


# ---------------------------------------------------------------- Class: discipline TLs assign classes to members

class ClassAssignmentView(APIView):
    """GET  class-assignment/?team=          classes of the team's discipline with counts, allocations, summary
    GET  class-assignment/items/?team=&template_id=&status=incomplete|completed|all   material codes of a class
    POST class-assignment/full/  {team, template_ids, user_id}           Fully Assigned
    POST class-assignment/split/ {team, template_id, allocations: [{user_id, count}]}
    DELETE class-assignment/<id>/?team=     remove one assignment
    Discipline TLs: their own team. Admins and Project Managers: every team, view only."""
    permission_classes = [IsAuthenticated]

    @staticmethod
    def _team_id(request):
        value = request.query_params.get('team') or (request.data.get('team') if hasattr(request, 'data') else None)
        return int(value) if str(value or '').isdigit() else None

    def get(self, request, action_name=None, **kwargs):
        try:
            team = assignments.team_for(request.user, self._team_id(request))
            if action_name == 'items':          # GET class-assignment/items/?team=&template_id=&status=
                return Response(assignments.class_items(team, request.query_params.get('template_id'),
                                                         request.query_params.get('status') or 'incomplete'))
            if action_name is not None:
                return Response({'error': 'Unknown action'}, status=status.HTTP_404_NOT_FOUND)
        except services.WorkflowError as exc:
            return error(exc)
        data = assignments.overview(request.user, team)
        data['teams'] = [{'id': t.id, 'code': t.code, 'name': t.name, 'discipline': t.discipline.discipline}
                         for t in assignments.assignment_teams(request.user)]
        return Response(data)

    def post(self, request, action_name=None, **kwargs):
        try:
            team = assignments.team_for(request.user, self._team_id(request), manage=True)
            if action_name == 'full':
                batches = assignments.assign_full(request.user, team, request.data.get('template_ids'),
                                                  request.data.get('user_id'))
            elif action_name == 'split':
                batches = assignments.assign_split(request.user, team, request.data.get('template_id'),
                                                   request.data.get('allocations'))
            else:
                return Response({'error': 'Unknown action'}, status=status.HTTP_404_NOT_FOUND)
        except services.WorkflowError as exc:
            return error(exc)
        return Response({'assigned': sum(b.count for b in batches), 'assignments': len(batches)})

    def delete(self, request, pk=None, **kwargs):
        if pk is None:
            return Response({'error': 'Unknown action'}, status=status.HTTP_404_NOT_FOUND)
        try:
            team = assignments.team_for(request.user, self._team_id(request), manage=True)
            assignments.unassign(request.user, team, pk)
        except services.WorkflowError as exc:
            return error(exc)
        return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------- Admin: teams

class TeamViewSet(viewsets.ViewSet):
    permission_classes = [CanManageTeams]

    @staticmethod
    def _teams(auto=False):
        return (Team.objects.select_related('leader')
                .prefetch_related(Prefetch('memberships', queryset=TeamMembership.objects.select_related('user')
                                           .order_by('user__first_name', 'user__username')))
                .annotate(pending_count=Count('requests', filter=Q(requests__status=MCR.SUBMITTED, requests__project_material__isnull=not auto))))

    def list(self, request):
        return Response(TeamSerializer(self._teams(is_auto_project(request)), many=True).data)

    def retrieve(self, request, pk=None):
        return Response(TeamSerializer(get_object_or_404(self._teams(), pk=pk)).data)

    def create(self, request):
        try:
            team = services.create_team(request.user, request.data.get('code'), request.data.get('name'))
        except services.WorkflowError as exc:
            return error(exc)
        return Response(TeamSerializer(self._teams().get(pk=team.pk)).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        team = get_object_or_404(Team, pk=pk)
        services.update_team(request.user, team, name=request.data.get('name'), is_active=request.data.get('is_active'))
        return Response(TeamSerializer(self._teams().get(pk=team.pk)).data)

    @action(detail=True, methods=['post'])
    def leader(self, request, pk=None):
        """{user_id} sets the Team Leader (null removes it). The TL's dashboard works at once."""
        team = get_object_or_404(Team, pk=pk)
        user_id = request.data.get('user_id')
        user = get_object_or_404(User, pk=user_id) if user_id else None
        try:
            services.set_leader(request.user, team, user)
        except services.WorkflowError as exc:
            return error(exc)
        return Response(TeamSerializer(self._teams().get(pk=team.pk)).data)

    @action(detail=True, methods=['post'])
    def members(self, request, pk=None):
        """{user_ids: [...]} adds the users to the team (moving them from another team)."""
        team = get_object_or_404(Team, pk=pk)
        ids = request.data.get('user_ids') or []
        if not isinstance(ids, list) or not all(str(i).isdigit() for i in ids):
            return Response({'error': 'user_ids must be a list of ids'}, status=status.HTTP_400_BAD_REQUEST)
        users = list(User.objects.filter(pk__in=ids))
        if len(users) != len(set(map(int, ids))):
            return Response({'error': 'Unknown user id'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            services.add_members(request.user, team, users)
        except services.WorkflowError as exc:
            return error(exc)
        return Response(TeamSerializer(self._teams().get(pk=team.pk)).data)

    @action(detail=True, methods=['delete'], url_path=r'members/(?P<user_id>\d+)')
    def remove_member(self, request, pk=None, user_id=None):
        team = get_object_or_404(Team, pk=pk)
        try:
            services.remove_member(request.user, team, get_object_or_404(User, pk=user_id))
        except services.WorkflowError as exc:
            return error(exc)
        return Response(TeamSerializer(self._teams().get(pk=team.pk)).data)

    @action(detail=False, methods=['get'])
    def users(self, request):
        """Active users with their current team / led team (for the member and TL pickers)."""
        teams = {m.user_id: m.team.code for m in TeamMembership.objects.select_related('team')}
        leads = {}
        for t in Team.objects.exclude(leader=None):
            leads.setdefault(t.leader_id, []).append(t.code)
        users = User.objects.filter(is_active=True).select_related('role').order_by('first_name', 'username')
        return Response([{
            'id': u.id, 'username': u.username, 'name': services.display_name(u),
            'role': u.role.name if u.role else None, 'team': teams.get(u.id), 'leads': leads.get(u.id, []),
        } for u in users])


# ---------------------------------------------------------------- history

class HistoryView(APIView):
    """Workflow history. Admin: everything. TL: events of the teams they lead. PM: events of the requests that
    reached them (plus those of teams they lead)."""
    permission_classes = [IsReviewer]
    MAX_EXPORT = 20000

    def queryset(self, request):
        params, auto = request.query_params, is_auto_project(request)
        qs = services.of_project(WorkflowEvent.objects.select_related(
            'actor', 'subject_user', 'team', 'request__project_material' if auto else 'request'), auto, 'request__')
        if not user_is_admin(request.user):
            seen = Q(team__in=services.led_teams(request.user))
            if services.is_project_manager(request.user):
                seen |= Q(request__in=services.pm_requests(request.user, auto))
            qs = qs.filter(seen).exclude(to_status=MCR.DRAFT)
        if (params.get('team') or '').isdigit():
            qs = qs.filter(team_id=params['team'])
        if params.get('action'):
            qs = qs.filter(action=params['action'].upper())
        if params.get('item_code'):
            material = 'project_material' if auto else 'item_code'
            qs = qs.filter(**{f'request__{material}__material_code__icontains': params['item_code'].strip()})
        if (params.get('user') or '').isdigit():
            qs = qs.filter(Q(actor_id=params['user']) | Q(request__author_id=params['user'])
                           | Q(subject_user_id=params['user']))
        qs, _ = date_range(qs, request, 'at')
        return qs.order_by('-at', '-id')

    def get(self, request, export=False):
        qs = self.queryset(request)
        if not export:
            return paginate(request, qs, EventSerializer)
        wb = Workbook()
        ws = wb.active
        ws.title = 'Workflow History'
        ws.append(['Date', 'Team', 'Material Code', 'Request', 'Action', 'By', 'User', 'From', 'To', 'Remarks'])
        for e in EventSerializer(qs[:self.MAX_EXPORT], many=True).data:
            ws.append([e['at'], e['team_code'], e['material_code'], e['request'], e['action_label'], e['actor_name'],
                       e['subject_name'], e['from_status'], e['to_status'], e['remarks']])
        out = BytesIO()
        wb.save(out)
        resp = HttpResponse(out.getvalue(),
                            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        resp['Content-Disposition'] = 'attachment; filename="workflow_history.xlsx"'
        return resp


class UserHistoryView(APIView):
    """User History: login / logout, daily target, work done, working hours and activities per user and day
    (user_history.py, also who sees whom). With a user id: one day of that user."""
    permission_classes = [IsReviewer]
    DEFAULT_DAYS = 30

    @staticmethod
    def _date(request, name, default):
        raw = request.query_params.get(name)
        if not raw:
            return default
        try:
            return parse_date(raw)
        except ValueError:          # well formed but not a date (2026-02-31)
            return None

    def get(self, request, user_id=None):
        users, auto = user_history.visible_users(request.user), is_auto_project(request)
        today = timezone.now().date()
        if user_id is not None:
            user = get_object_or_404(users, pk=user_id)
            day = self._date(request, 'date', today)
            if day is None:
                return self._bad_date()
            row = next(iter(user_history.rows(request.user, [user], day, day, auto)), None)
            if row is None:
                return Response({'error': 'No activity on this date.'}, status=status.HTTP_404_NOT_FOUND)
            return Response({'summary': row, 'activities': user_history.activities(request.user, user, day, auto)})

        last = self._date(request, 'to', today)
        first = self._date(request, 'from', last and last - timedelta(days=self.DEFAULT_DAYS))
        if first is None or last is None:
            return self._bad_date()
        params = request.query_params
        users = list(users)
        chosen = [u for u in users if str(u.id) == params['user']] if params.get('user') else users
        rows = user_history.rows(request.user, chosen, first, last, auto)
        wanted = {'completed': True, 'not_completed': False}.get(params.get('target'))
        if wanted is not None:      # users without a daily target are in neither list
            rows = [r for r in rows if r['target_completed'] is wanted]
        try:
            page = max(1, int(params.get('page', 1)))
            size = min(MAX_PAGE_SIZE, max(1, int(params.get('page_size', 25))))
        except ValueError:
            page, size = 1, 25
        return Response({'count': len(rows), 'page': page, 'page_size': size,
                         'results': rows[(page - 1) * size: page * size],
                         'users': [{'id': u.id, 'name': services.display_name(u)} for u in users],
                         'can_set_targets': daily_targets.can_set(request.user)})

    @staticmethod
    def _bad_date():
        return Response({'error': 'Dates must be YYYY-MM-DD.'}, status=status.HTTP_400_BAD_REQUEST)


class UserTargetsView(APIView):
    """Daily targets (User History, Set Targets). Admin: every user with a target; TL: the members of their teams."""
    permission_classes = [IsTeamLeaderOrAdmin]

    def get(self, request):
        auto = is_auto_project(request)
        users = daily_targets.settable_users(request.user, auto)
        today = timezone.now().date()
        targets = daily_targets.Targets([u.pk for u in users], today, today, auto)
        return Response({'today': today, 'users': [
            {'id': u.id, 'name': services.display_name(u), 'target': targets.get(u.id, today)} for u in users]})

    def post(self, request):
        raw = request.data.get('date')
        try:
            day = parse_date(str(raw)) if raw else timezone.now().date()
        except ValueError:          # well formed but not a date (2026-02-31)
            day = None
        try:
            count = daily_targets.set_targets(request.user, request.data.get('user_ids'), request.data.get('target'), day,
                                              is_auto_project(request))
        except services.WorkflowError as exc:
            return error(exc)
        return Response({'updated': count})
