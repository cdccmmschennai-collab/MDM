"""
APIs of Project 1101 (MM Auto Generate); closed to sessions of any other project.

    project-materials/                       GET (paged, ?search=, ?list=queue|drafts|submitted), POST
    project-materials/<id>/                  GET, PUT, DELETE (own draft)
                                             POST / PUT with submit=true: with a Material Code, else a draft
    project-materials/summary/               GET              counts of My Work and My Status
    project-materials/daily-production/      GET ?date=       Material Codes the user generated per day
    project-materials/class-attributes/      GET ?class_id=   attributes of a class, to fill in the form
    project-materials/preview/               POST             generated texts of the form
    project-materials/previous/              GET ?before=<id> the material submitted before
    project-materials/<id>/attachments/      GET, POST (file); <attachment>/ DELETE; <attachment>/download/ GET
    project-classes/                         GET, POST (Admin)
    project-classes/<id>/                    PUT (Admin)
"""
import mimetypes
import os

from django.db import IntegrityError, transaction
from django.db.models import Count, OuterRef, Q, Subquery
from django.db.models.functions import TruncDate
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import SearchFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from core.models import User
from core.permissions import PagePermission
from core.project_rules import AUTO_PROJECT, CLASS_PAGE, MATERIAL_API, is_auto_project
from library.models import (
    ClassMaster, DisciplineMaster, ProjectMaterial, ProjectMaterialAttribute, ProjectMaterialReference,
)
from library.project_serializers import (
    ProjectClassSerializer, ProjectMaterialAttachmentSerializer, ProjectMaterialListSerializer,
    ProjectMaterialSerializer, TextPreviewSerializer,
)
from library.services import class_master as classes
from library.services.project_codes import (
    CodeError, assign_class_codes, assign_discipline_codes, next_material_code,
)
from library.services.project_texts import Row, po_text, short_description
from library.views import ATTACHMENT_EXTENSIONS, ATTACHMENT_MAX_BYTES, ATTACHMENT_MAX_PER_ITEM


class IsAutoProject(BasePermission):
    message = 'Open Project 1101 to use this page.'

    def has_permission(self, request, view):
        return is_auto_project(request)


class Pagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = 'page_size'
    max_page_size = 200


WAITING = Q(material_code__isnull=True, deleted_date__isnull=True)      # not submitted yet


class ProjectMaterialViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAutoProject, PagePermission]
    page_route = MATERIAL_API
    lookup_value_regex = '[0-9]+'
    pagination_class = Pagination
    filter_backends = [SearchFilter]
    search_fields = ['material_code', 'short_desc', 'part_number', 'class_master__class_name',
                     'class_master__project_class_name', 'references__manufacturer_part_number',
                     'references__manufacturer_name']

    def get_serializer_class(self):
        return ProjectMaterialListSerializer if self.action == 'list' else ProjectMaterialSerializer

    def get_required_action(self, request):
        # the project's own actions; the standard ones (list, create, ...) are known to PagePermission
        if self.action in ('class_attributes', 'preview', 'previous', 'attachment_download', 'summary',
                           'daily_production'):
            return 'view'
        if self.action in ('attachments', 'attachment'):
            return 'view' if request.method in ('GET', 'HEAD', 'OPTIONS') else 'edit'
        return None

    def get_queryset(self):
        qs = (ProjectMaterial.objects.filter(project_code=AUTO_PROJECT, deleted_date__isnull=True)
              .select_related('class_master__noun', 'class_master__modifier1', 'class_master__modifier2',
                              'class_master__modifier3', 'discipline').order_by('-id'))
        if self.action in ('list', 'daily_production'):
            lists = {'queue': WAITING, 'drafts': WAITING & Q(created_by=self.request.user.id),
                     'submitted': Q(submitted_by=self.request.user.id)}
            name = self.request.query_params.get('list')
            if name == 'submitted':
                qs = qs.order_by('-serial')         # latest submission first
            return qs.filter(lists.get(name, Q())).annotate(modified_by_username=Subquery(
                User.objects.filter(pk=OuterRef('modified_by')).values('username')[:1]))
        return qs.prefetch_related('attributes', 'references__manufacturer')

    @action(detail=False, methods=['get'], url_path='class-attributes')
    def class_attributes(self, request):
        class_id = request.query_params.get('class_id', '')
        cls = ClassMaster.objects.filter(pk=class_id).first() if class_id.isdigit() else None
        if cls is None:
            return Response({'detail': 'Class not found.'}, status=status.HTTP_404_NOT_FOUND)
        return Response(classes.class_attributes(cls))

    @action(detail=False, methods=['post'])
    def preview(self, request):
        """Short Description and PO Text of what is on the form; nothing is saved."""
        serializer = TextPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pk = str(request.data.get('id') or '')
        saved = self.get_queryset().filter(pk=pk).first() if pk.isdigit() else None
        return Response(self._texts(data.get('class_master'), saved, data.get('attributes', [])))

    @action(detail=False, methods=['get'])
    def previous(self, request):
        """The material submitted before ?before=<id>; the latest one without it, or when that is a draft."""
        submitted = self.get_queryset().filter(serial__isnull=False)
        before = request.query_params.get('before', '')
        serial = submitted.filter(pk=before).values_list('serial', flat=True).first() if before.isdigit() else None
        if serial is not None:
            submitted = submitted.filter(serial__lt=serial)
        return Response({'id': submitted.order_by('-serial').values_list('id', flat=True).first()})

    @action(detail=False, methods=['get'])
    def summary(self, request):
        """Counted from the materials on every request. A draft belongs to who began it, a Material Code to who submitted."""
        me = request.user.id
        counts = ProjectMaterial.objects.filter(project_code=AUTO_PROJECT).aggregate(
            draft=Count('id', filter=WAITING & Q(created_by=me)),
            submitted=Count('id', filter=Q(submitted_by=me)),
            deleted=Count('id', filter=Q(deleted_date__isnull=False, created_by=me)),
            today=Count('id', filter=Q(submitted_by=me, submitted_date__date=timezone.now().date())))
        return Response({**counts, 'total': counts['draft'] + counts['submitted'] + counts['deleted']})

    @action(detail=False, methods=['get'], url_path='daily-production')
    def daily_production(self, request):
        """Material Codes the user generated: how many on each day, and those of ?date= (default: today)."""
        today = timezone.now().date()
        try:
            date = parse_date(request.query_params.get('date') or today.isoformat())
        except ValueError:                  # e.g. 2026-02-31
            date = None
        if date is None:
            raise ValidationError({'detail': 'The date is not valid.'})
        mine = self.get_queryset().filter(submitted_by=request.user.id)
        days = (mine.order_by().annotate(day=TruncDate('submitted_date')).values('day')
                .annotate(count=Count('id')).order_by('-day').values('day', 'count'))
        rows = mine.filter(submitted_date__date=date).order_by('-serial')
        return Response({'today': today, 'date': date, 'days': list(days),
                         'results': ProjectMaterialListSerializer(rows, many=True).data})

    def create(self, request):
        return self._save(request, None)

    def update(self, request, pk=None):
        return self._save(request, pk)

    @transaction.atomic
    def destroy(self, request, pk=None):
        """Only the user's own draft; it is marked as deleted, not removed. A Material Code stays for good."""
        # locked: the draft may be submitted at this moment
        material = get_object_or_404(self.get_queryset().select_for_update(of=('self',)), pk=pk)
        if material.material_code:
            raise ValidationError({'detail': 'A submitted material cannot be deleted.'})
        if material.created_by != request.user.id:
            raise PermissionDenied('Only the user who created this draft can delete it.')
        material.deleted_date, material.modified_by = timezone.now(), request.user.id
        material.save(update_fields=['deleted_date', 'modified_by', 'modified_date'])
        return Response(status=status.HTTP_204_NO_CONTENT)

    def _save(self, request, pk):
        """Saves a draft or the changes of a material; with submit=true a draft also gets its Material Code."""
        submit = request.data.get('submit') is True
        try:
            if submit:                      # classes / disciplines added since get their code first
                assign_class_codes()
                assign_discipline_codes()
            with transaction.atomic():
                material = None
                if pk is not None:
                    # locked: two users saving the same material one after the other, never mixed
                    material = self.get_queryset().select_for_update(of=('self',)).filter(pk=pk).first()
                    if material is None:
                        return Response({'detail': 'Material not found.'}, status=status.HTTP_404_NOT_FOUND)
                serializer = ProjectMaterialSerializer(material, data=request.data, context={'submit': submit})
                serializer.is_valid(raise_exception=True)
                loaded = request.data.get('modified_date')
                if material and loaded and loaded != serializer.fields['modified_date'].to_representation(
                        material.modified_date):
                    return Response({'detail': 'This material was changed by another user meanwhile. '
                                               'Open it again to see the latest data.'}, status=status.HTTP_409_CONFLICT)
                data = serializer.validated_data
                attributes, references = data.pop('attributes', None), data.pop('references', None)
                texts = self._texts(data['class_master'], material, attributes)
                if material is None:
                    material = ProjectMaterial(project_code=AUTO_PROJECT, created_by=request.user.id)
                for field, value in {**data, **texts}.items():
                    setattr(material, field, value)
                material.modified_by = request.user.id
                if submit and not material.material_code:       # a code once given never changes
                    self._give_code(material, references)
                    material.submitted_by = request.user.id
                material.save()
                self._save_rows(material, attributes, references)
        except CodeError as exc:
            raise ValidationError({'detail': str(exc)})
        return self._answer(material.pk, status.HTTP_201_CREATED if pk is None else status.HTTP_200_OK)

    @staticmethod
    def _give_code(material, references):
        if references is None:
            references = material.references.values('manufacturer_part_number') if material.pk else []
        has_part = any(r.get('manufacturer_part_number') for r in references)
        class_code = ClassMaster.objects.values_list('class_code', flat=True).get(pk=material.class_master_id)
        discipline_code = (DisciplineMaster.objects.values_list('discipline_code', flat=True)
                           .get(pk=material.discipline_id))
        material.material_code, material.serial = next_material_code(AUTO_PROJECT, class_code, discipline_code, has_part)
        material.submitted_date = timezone.now()

    @staticmethod
    def _texts(cls, saved, attributes):
        """Generated texts for the given attributes (None: those saved). Rows whose attribute was deleted from the
        master are not sent back by the form, but they stay on the material and in its texts."""
        rows = []
        if saved is not None:
            rows = [(a.sequence_number, Row(a.attribute_id, a.attribute_name, a.value_text,
                                            a.value.item_value_abbreviation if a.value else '', a.mandatory))
                    for a in saved.attributes.select_related('value')
                    if attributes is None or a.attribute_id is None]
        for i, a in enumerate(attributes or [], 1):
            value = a.get('value')
            rows.append((i, Row(a['attribute'].pk, a['attribute'].attribute_value, a.get('value_text', ''),
                                value.item_value_abbreviation if value else '')))
        rows = [row for _, row in sorted(rows, key=lambda r: r[0])]
        return {'short_desc': short_description(cls, rows), 'po_text': po_text(rows)}

    # ---------- attachments: the same files and limits as in Project 1100 ----------

    @action(detail=True, methods=['get', 'post'])
    def attachments(self, request, pk=None):
        material = self.get_object()
        if request.method == 'GET':
            return Response(ProjectMaterialAttachmentSerializer(material.attachments.all(), many=True).data)
        upload = request.FILES.get('file')
        if not upload:
            raise ValidationError({'detail': 'No file received.'})
        # only the base name, whichever path separator the browser sent
        name = (upload.name or '').replace('\\', '/').rsplit('/', 1)[-1].strip()[:255]
        ext = os.path.splitext(name)[1].lower()
        if ext not in ATTACHMENT_EXTENSIONS:
            raise ValidationError({'detail': 'File type not allowed. Use PDF, Word, Excel/CSV or an image.'})
        if upload.size == 0:
            raise ValidationError({'detail': 'The file is empty.'})
        if upload.size > ATTACHMENT_MAX_BYTES:
            raise ValidationError({'detail': 'File is larger than 25 MB.'})
        if material.attachments.count() >= ATTACHMENT_MAX_PER_ITEM:
            raise ValidationError({'detail': f'A material can have at most {ATTACHMENT_MAX_PER_ITEM} attachments.'})
        row = material.attachments.create(file=upload, file_name=name, file_type=ext.lstrip('.'), file_size=upload.size,
                                          created_by=request.user.id, modified_by=request.user.id)
        return Response(ProjectMaterialAttachmentSerializer(row).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=['delete'], url_path=r'attachments/(?P<attachment_id>[0-9]+)')
    def attachment(self, request, pk=None, attachment_id=None):
        get_object_or_404(self.get_object().attachments, pk=attachment_id).delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=['get'], url_path=r'attachments/(?P<attachment_id>[0-9]+)/download')
    def attachment_download(self, request, pk=None, attachment_id=None):
        row = get_object_or_404(self.get_object().attachments, pk=attachment_id)
        if not row.file.storage.exists(row.file.name):
            raise Http404('File not found')
        response = FileResponse(row.file.open('rb'), as_attachment=True, filename=row.file_name,
                                content_type=mimetypes.guess_type(row.file_name)[0] or 'application/octet-stream')
        response['X-Content-Type-Options'] = 'nosniff'
        return response

    def _answer(self, pk, http_status=status.HTTP_200_OK):
        return Response(ProjectMaterialSerializer(self.get_queryset().get(pk=pk)).data, status=http_status)

    @staticmethod
    def _save_rows(material, attributes, references):
        """Replaces the material's rows; None = not sent, left as they are."""
        if attributes is not None:
            # rows whose attribute was deleted from the master cannot be sent back: they stay as saved
            material.attributes.filter(attribute__isnull=False).delete()
            ProjectMaterialAttribute.objects.bulk_create(
                ProjectMaterialAttribute(material=material, sequence_number=i,
                                         attribute_name=a['attribute'].attribute_value, **a)
                for i, a in enumerate(attributes, 1))
        if references is not None:
            material.references.all().delete()
            ProjectMaterialReference.objects.bulk_create(
                ProjectMaterialReference(material=material, **r) for r in references)


class ProjectClassViewSet(viewsets.GenericViewSet):
    permission_classes = [IsAutoProject, PagePermission]
    page_route = CLASS_PAGE[0]
    serializer_class = ProjectClassSerializer

    def get_queryset(self):
        return classes.visible_classes().select_related('noun', 'modifier1', 'modifier2', 'modifier3')

    def list(self, request):
        classes.sync_classes()              # new / renamed templates, as for the Class dropdown of Project 1100
        self._codes()
        return Response(ProjectClassSerializer(self.get_queryset().order_by('class_code'), many=True).data)

    def create(self, request):
        return self._save(None, request, status.HTTP_201_CREATED)

    def update(self, request, pk=None):
        return self._save(self.get_object(), request, status.HTTP_200_OK)

    def _save(self, instance, request, http_status):
        try:
            with transaction.atomic():
                cls = classes.save_class(instance, request.data, request.user.id)
        except classes.ClassError as exc:
            raise ValidationError({'detail': str(exc)})
        except IntegrityError:              # the same class saved by someone else at this moment
            raise ValidationError({'detail': 'This class already exists.'})
        self._codes()
        return Response(ProjectClassSerializer(ClassMaster.objects.get(pk=cls.pk)).data, status=http_status)

    @staticmethod
    def _codes():
        try:
            assign_class_codes()
        except CodeError as exc:
            raise ValidationError({'detail': str(exc)})
