"""
APIs of Project 1101 (MM Auto Generate); closed to sessions of any other project.

    project-materials/                       GET (paged, ?search=, ?status=, ?list=queue|all or the user's own
                                             drafts|submitted|returned|mine), POST
    project-materials/<id>/                  GET, PUT, DELETE (own draft)
                                             POST / PUT with submit=true: generates the Material Code (once) and sends the
                                             material to approval (workflow/project_materials.py); else a draft
    project-materials/class-attributes/      GET ?class_id=   attributes of a class, to fill in the form
    project-materials/attribute-values/      GET ?class_id=&attribute_id=   values of the Value dropdown
    project-materials/class-discipline/      GET ?class_id=   discipline of a class, to fill in the form
    project-materials/manufacturer/          GET ?name=       master record of a manufacturer typed in full
    project-materials/hers-number/           POST             tick of a manufacturer row: generates its HERS Number
    project-materials/preview/               POST             generated texts of the form
    project-materials/previous/              GET ?before=<id> the material submitted before
    project-materials/<id>/attachments/      GET, POST (file); <attachment>/ DELETE; <attachment>/download/ GET
    project-classes/                         GET, POST (Admin)
    project-classes/<id>/                    PUT (Admin)
"""
import mimetypes
import os

from django.db import IntegrityError, transaction
from django.db.models import OuterRef, Subquery
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import NotFound, PermissionDenied, ValidationError
from rest_framework.filters import SearchFilter
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from core.models import User
from core.permissions import PagePermission
from core.project_rules import AUTO_PROJECT, CLASS_PAGE, MATERIAL_API, is_auto_project
from library.models import (
    AttributeMaster, ClassMaster, DisciplineMaster, ManufacturerDetails, ProjectMaterial, ProjectMaterialAttribute,
    ProjectMaterialReference,
)
from library.project_serializers import (
    MaterialReferenceSerializer, ProjectClassSerializer, ProjectMaterialAttachmentSerializer,
    ProjectMaterialListSerializer, ProjectMaterialSerializer, TextPreviewSerializer,
)
from library.services import class_master as classes
from library.services.hers_numbers import give_hers_number, known_hers_numbers
from library.services.project_codes import (
    CodeError, assign_class_codes, assign_discipline_codes, next_material_code,
)
from library.services.project_texts import Row, po_text, reference_details, short_description
from library.views import ATTACHMENT_EXTENSIONS, ATTACHMENT_MAX_BYTES, ATTACHMENT_MAX_PER_ITEM
from workflow import project_materials as approval, project_work
from workflow.models import MaterialChangeRequest as MCR
from workflow.services import WorkflowError, visible_requests


class IsAutoProject(BasePermission):
    message = 'Open Project 1101 to use this page.'

    def has_permission(self, request, view):
        return is_auto_project(request)


class Pagination(PageNumberPagination):
    page_size = 12
    page_size_query_param = 'page_size'
    max_page_size = 200


# lists of the user's own materials: stage (None: all) and order
OWN_LISTS = {'drafts': ((MCR.DRAFT,), '-modified_date'), 'mine': (None, '-modified_date'),
             'submitted': ((MCR.SUBMITTED, MCR.PENDING_PM, MCR.REJECTED, MCR.APPROVED), '-sent_at'),
             # rejected by the TL or the PM: back to the user who submitted it
             'returned': ((MCR.REJECTED,), '-returned_at')}


class ProjectMaterialViewSet(mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAutoProject, PagePermission]
    page_route = MATERIAL_API
    lookup_value_regex = '[0-9]+'
    pagination_class = Pagination
    filter_backends = [SearchFilter]
    search_fields = ['material_code', 'short_desc', 'part_number', 'class_master__class_name',
                     'class_master__project_class_name', 'references__manufacturer_part_number',
                     'references__manufacturer_name']

    serializer_class = ProjectMaterialSerializer

    def get_required_action(self, request):
        # the project's own actions; the standard ones (list, create, ...) are known to PagePermission
        if self.action in ('class_attributes', 'class_discipline', 'attribute_values', 'manufacturer', 'preview',
                           'previous', 'attachment_download'):
            return 'view'
        if self.action == 'hers_number':
            return 'create'
        if self.action in ('attachments', 'attachment'):
            return 'view' if request.method in ('GET', 'HEAD', 'OPTIONS') else 'edit'
        return None

    def get_queryset(self):
        qs = (ProjectMaterial.objects.filter(project_code=AUTO_PROJECT, deleted_date__isnull=True)
              .select_related('class_master__noun', 'class_master__modifier1', 'class_master__modifier2',
                              'class_master__modifier3', 'discipline').order_by('-id'))
        return qs.prefetch_related('attributes', 'references__manufacturer')

    def list(self, request):
        name, stage = request.query_params.get('list'), request.query_params.get('status')
        if name in OWN_LISTS:
            stages, order = OWN_LISTS[name]
            qs = project_work.materials(request.user).order_by(order, '-id')
        else:
            stages, qs = (MCR.DRAFT,) if name == 'queue' else None, project_work.materials().order_by('-id')
        if stages:
            qs = qs.filter(stage__in=stages)
        if stage:
            qs = qs.filter(stage__in=MCR.OPEN if stage == 'OPEN' else (stage,))
        rows = self.paginate_queryset(self.filter_queryset(qs).annotate(modified_by_username=Subquery(
            User.objects.filter(pk=OuterRef('modified_by')).values('username')[:1])))
        ids = [m.last_request for m in rows if m.last_request]
        context = {'visible': set(visible_requests(request.user, auto=True).filter(id__in=ids).values_list('id', flat=True)),
                   'requests': MCR.objects.select_related('author', 'team', 'reviewer__role', 'project_material').in_bulk(ids)}
        return self.get_paginated_response(ProjectMaterialListSerializer(rows, many=True, context=context).data)

    @staticmethod
    def _asked_class(request):
        class_id = request.query_params.get('class_id', '')
        cls = ClassMaster.objects.filter(pk=class_id).first() if class_id.isdigit() else None
        if cls is None:
            raise NotFound('Class not found.')
        return cls

    @action(detail=False, methods=['get'], url_path='class-attributes')
    def class_attributes(self, request):
        return Response(classes.class_attributes(self._asked_class(request)))

    @action(detail=False, methods=['get'], url_path='class-discipline')
    def class_discipline(self, request):
        return Response({'discipline': classes.class_discipline(self._asked_class(request))})

    @action(detail=False, methods=['get'], url_path='attribute-values')
    def attribute_values(self, request):
        attribute_id = request.query_params.get('attribute_id', '')
        if not AttributeMaster.objects.filter(pk=attribute_id if attribute_id.isdigit() else None).exists():
            raise NotFound('Attribute not found.')
        return Response(classes.attribute_values(self._asked_class(request), int(attribute_id)))

    @staticmethod
    def _manufacturer(row):
        return row and {'id': row.pk, 'manufacturer_name': row.manufacturer_name, 'manufacturer_code': row.manufacturer_code}

    @action(detail=False, methods=['get'])
    def manufacturer(self, request):
        """The whole master: the suggestions of the page hold only manufacturers used in Project 1100."""
        name = request.query_params.get('name', '').strip()
        rows = ManufacturerDetails.objects.filter(manufacturer_name__iexact=name).order_by('id') if name else []
        exact = [r for r in rows if r.manufacturer_name == name]
        return Response({'manufacturer': self._manufacturer(next(iter([*exact, *rows]), None))})

    @action(detail=False, methods=['post'], url_path='hers-number')
    def hers_number(self, request):
        """HERS Number of a manufacturer and part number, generated and saved when they have none yet."""
        serializer = MaterialReferenceSerializer(data={field: request.data.get(field) or default for field, default in (
            ('manufacturer', None), ('manufacturer_name', ''), ('manufacturer_part_number', ''))})
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                number = give_hers_number(AUTO_PROJECT, serializer.validated_data, request.user.id)
        except CodeError as exc:
            raise ValidationError({'detail': str(exc)})
        return Response({'hers_number': number,
                         'manufacturer': self._manufacturer(serializer.validated_data.get('manufacturer'))})

    @action(detail=False, methods=['post'])
    def preview(self, request):
        """Short Description and PO Text of what is on the form; nothing is saved."""
        serializer = TextPreviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        pk = str(request.data.get('id') or '')
        saved = self.get_queryset().filter(pk=pk).first() if pk.isdigit() else None
        known_hers_numbers(AUTO_PROJECT, data.get('references'))
        return Response(self._texts(data.get('class_master'), saved, data.get('attributes', []), data.get('references')))

    @action(detail=False, methods=['get'])
    def previous(self, request):
        """The material submitted before ?before=<id>; the latest one without it, or when that is a draft."""
        submitted = self.get_queryset().filter(serial__isnull=False)
        before = request.query_params.get('before', '')
        serial = submitted.filter(pk=before).values_list('serial', flat=True).first() if before.isdigit() else None
        if serial is not None:
            submitted = submitted.filter(serial__lt=serial)
        return Response({'id': submitted.order_by('-serial').values_list('id', flat=True).first()})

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
        """Saves a draft or a returned material; with submit=true it goes to the Team Leader, a draft with its new
        Material Code."""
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
                    approval.check_editable(request.user, material, submit)
                serializer = ProjectMaterialSerializer(material, data=request.data, context={'submit': submit})
                serializer.is_valid(raise_exception=True)
                loaded = request.data.get('modified_date')
                if material and loaded and loaded != serializer.fields['modified_date'].to_representation(
                        material.modified_date):
                    return Response({'detail': 'This material was changed by another user meanwhile. '
                                               'Open it again to see the latest data.'}, status=status.HTTP_409_CONFLICT)
                data = serializer.validated_data
                attributes, references = data.pop('attributes', None), data.pop('references', None)
                known_hers_numbers(AUTO_PROJECT, references)        # only read: the tick of the row generates them
                texts = self._texts(data['class_master'], material, attributes, references)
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
                if submit:                      # refused (no Team Leader): nothing is saved, no number is used
                    approval.submit(request.user, material)
        except CodeError as exc:
            raise ValidationError({'detail': str(exc)})
        except WorkflowError as exc:
            return Response({'detail': exc.message}, status=exc.status)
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
    def _texts(cls, saved, attributes, references):
        """Generated texts for the given attributes and manufacturers (None: those saved). Rows whose attribute was deleted from the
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
        if references is None:
            references = saved.references.select_related('manufacturer') if saved is not None else []
        return {'short_desc': short_description(cls, rows),
                'po_text': po_text(rows, [reference_details(r) for r in references])}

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
        material = self.get_object()
        if approval.is_waiting(material):
            raise ValidationError({'detail': 'The files cannot be deleted while the material waits for approval.'})
        get_object_or_404(material.attachments, pk=attachment_id).delete()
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
        return Response(self.get_serializer(self.get_queryset().get(pk=pk)).data, status=http_status)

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
