from dataclasses import field
from io import BytesIO
import os
import Levenshtein
from click import Path
from django.conf import settings
from django.contrib.postgres import search
from django.db import IntegrityError
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404
from core.models import User
from core.permissions import IsAdminRole, PagePermission

# Excel upload/download "model" key -> screen (core_page.route) it belongs to
MODEL_TO_ROUTE = {
    'uom': ['uoms', 'uom-master-1'],  # both screens show the same UOM records
    'attribute': ['attributes', 'attribute-master-1'],  # both screens show the same attribute records
    'attribute_values_units': 'attributevalues',
    'manufacturer_details': ['manufacturer-details', 'manufacturer-details-1'],  # both screens show the same manufacturer records
    'manufacturer_profile': 'manufacturer-profile',
    'manufacturer-reference': ['manufacturer-reference', 'manufacturer-reference-1'],  # both screens show the same manufacturer reference records
    'discipline': ['discipline', 'discipline-1'],  # both screens show the same discipline records
    'item-category': 'item-category',
    'value-master': ['value-master', 'value-master-1'],  # both screens show the same value records
    'noun': ['noun-master', 'noun-master-1'],  # both screens show the same noun records
    'modifier': ['modifier-master', 'modifier-master-1'],  # both screens show the same modifier records
    'template-master': 'template-master',
    'classification-value': ['classification-value', 'classification-value-1'],  # both screens show the same classification value records
    'classification-master': ['classification-master', 'classification-master-1'],  # both screens show the same classification master records
    'material_group': ['material-group', 'material-group-1'],  # both screens show the same material group records
    'item_source': ['item-source', 'item-source-1'],  # both screens show the same item source records
    'datasource': 'data-source',
}


class ModelRoutePermissionMixin:
    """Resolves the screen from the 'model' key in the request body (upload/download APIs)."""
    permission_classes = [PagePermission]

    def get_page_route(self, request):
        return MODEL_TO_ROUTE.get(request.data.get('model'))
from rest_framework.response import Response 
from rest_framework import viewsets,permissions,generics,status
from rest_framework.views import APIView
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
import mimetypes
from openpyxl import Workbook
import pandas as pd
from django.db.models import Func, IntegerField, Subquery, OuterRef,ProtectedError, Count, Exists

from library.tasks import process_download_task, process_upload_task

from .models import AttributeMaster, ClassificationMaster, ClassificationMasterAttribute, ClassificationValue, ClassificationValueAttribute, DataSourceMaster, DisciplineMaster, ItemCategoryMaster, ItemMaster, ItemMasterAttribute, ItemMasterManufacturerReference, ItemSource, ManufacturerDetails, ManufacturerProfile, ManufacturerReferenceDetails, MaterialGroup, ModifierMaster, NounMaster, TemplateAttribute, TemplateMaster, UomMaster,AttributeValuesUnits, UploadJob, ValueMaster,ProjectConfiguration
from .serializers import AttributeMasterSerializer, AttributeMaster1Serializer, ExistingItemSearchSerializer, ExistingSourceItemSearchSerializer, ClassificationMasterSerializer, ClassificationValueSerializer, DataSourceMasterSerializer, DisciplineMasterSerializer, ItemCategoryMasterSerializer, ItemMasterManufacturerReferenceSerializer, ItemMasterSerializer, ItemSourceSerializer, ManufacturerDetailsSerializer, ManufacturerDetails1Serializer, ManufacturerProfileSerializer, ManufacturerReferenceDetailsFuzzySerializer, ManufacturerReferenceDetailsSerializer, MaterialGroupSerializer, MaterialGroup1Serializer, ModifierMasterSerializer, ModifierMaster1Serializer, NounMasterSerializer, NounMaster1Serializer, ProjectConfigurationSerializer, TemplateAttributeSerializer, TemplateMasterSerializer, UomMasterSerializer, UomMaster1Serializer,AttributeValuesUnitsSerializer, ValueMasterSerializer, ValueMaster1Serializer
from .report import PLACEHOLDER_VALUES
from .ModelTemplate import MODEL_CONFIG, ModelTemplateHandler, cleanup_django_temp_uploads

from library.tasks import process_upload_task
from pathlib import Path
from rest_framework.decorators import action
from rest_framework.pagination import PageNumberPagination
from rest_framework.filters import SearchFilter
from django.db.models import Q, F, FloatField, ExpressionWrapper
from django.contrib.postgres.search import TrigramSimilarity
from rapidfuzz import fuzz
from django.db.models.functions import Length, Greatest, Lower, Trim
from django.db.models import Q, F, Value, FloatField, IntegerField, ExpressionWrapper, Case, When
import logging
from Levenshtein import distance

from library import serializers
from .models import ClassMaster, ItemMasterAttachments
from .serializers import ItemMasterAttachmentSerializer

logger = logging.getLogger(__name__)

class StandardResultsSetPagination(PageNumberPagination):
    page_size = 50
    page_size_query_param = 'page_size'
    max_page_size = 500


# class BookViewSet(viewsets.ModelViewSet):
#     queryset = Book.objects.all()
#     serializer_class = BookSerializer
#     permission_classes=[PagePermission]
    

# class StudentViewSet(viewsets.ModelViewSet):
#     queryset = Student.objects.all()
#     serializer_class = StudentSerializer
#     permission_classes=[PagePermission]

class UserTrackingModelViewSet(viewsets.ModelViewSet):    
    def perform_create(self, serializer):
        serializer.save(
            created_by=self.request.user.id,
            modified_by=self.request.user.id
        )

    def perform_update(self, serializer):
        serializer.save(modified_by=self.request.user.id)


class UomViewSet(UserTrackingModelViewSet):
    queryset = UomMaster.objects.all().order_by('uom_code')
    serializer_class = UomMasterSerializer
    permission_classes=[PagePermission]


class UomMaster1ViewSet(UomViewSet):
    """Master 1 > UOM Master 1: the same UOM records, under that screen's own permissions,
    plus a read-only Status: "Used" when any Item Source record has the UOM Code, else "Not Used".
    Worked out by the database on every request, so it always reflects the current Item Source data."""
    page_route = 'uom-master-1'
    serializer_class = UomMaster1Serializer

    def get_queryset(self):
        # one EXISTS sub-query per UOM: true as soon as one Item Source row has this UOM Code
        # (any number of Item Source rows with the same code still gives one "Used")
        return super().get_queryset().annotate(
            is_used=Exists(ItemSource.objects.filter(uom__uom_code=OuterRef('uom_code')))
        )


class AttributeMasterViewSet(UserTrackingModelViewSet):
    queryset = AttributeMaster.objects.all().order_by('attribute_value')
    serializer_class = AttributeMasterSerializer
    permission_classes=[PagePermission]


class AttributeMaster1ViewSet(AttributeMasterViewSet):
    """Master 1 > Attribute Master 1: the same attribute records, under that screen's own permissions,
    plus a read-only Status: "Used" when any Classification Master template has the attribute, else "Not Used".
    Worked out by the database on every request, so it always reflects the current Classification Master data."""
    page_route = 'attribute-master-1'
    serializer_class = AttributeMaster1Serializer

    def get_queryset(self):
        # one EXISTS sub-query per attribute: true as soon as one template has it
        # (any number of templates with the same attribute still gives one "Used")
        return super().get_queryset().annotate(
            is_used=Exists(ClassificationMasterAttribute.objects.filter(attribute_id=OuterRef('pk')))
        )


class AttributeValuesUnitsViewSet(UserTrackingModelViewSet):
    queryset = AttributeValuesUnits.objects.all().order_by('attribute_units')
    serializer_class = AttributeValuesUnitsSerializer
    permission_classes=[PagePermission]

class ManufacturerDetailsViewSet(UserTrackingModelViewSet):
    queryset = ManufacturerDetails.objects.all().order_by('manufacturer_name')
    serializer_class = ManufacturerDetailsSerializer
    permission_classes=[PagePermission]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        try:
            self.perform_destroy(instance)
        except ProtectedError:
            return Response(
                {"detail": "This item is referenced by other records. Please remove those references first."},
                status=status.HTTP_400_BAD_REQUEST
            )
        except IntegrityError:
            return Response(
                {"detail": "This item cannot be deleted due to database constraints."},
                status=status.HTTP_400_BAD_REQUEST
            )
        return Response(status=status.HTTP_204_NO_CONTENT)


class ManufacturerDetails1ViewSet(ManufacturerDetailsViewSet):
    """Master 1 > Manufacturer Details 1: the same manufacturer records (same protected delete),
    under that screen's own permissions, plus a read-only Status: "Used" when any Manufacturer Reference
    record has the manufacturer, else "Not Used".
    Worked out by the database on every request, so it always reflects the current Manufacturer Reference data."""
    page_route = 'manufacturer-details-1'
    serializer_class = ManufacturerDetails1Serializer

    def get_queryset(self):
        # one EXISTS sub-query per manufacturer: true as soon as one reference row has it
        queryset = super().get_queryset().annotate(
            is_used=Exists(ManufacturerReferenceDetails.objects.filter(manufacturer_id=OuterRef('pk')))
        )
        # the list shows only "Used" manufacturers; edit / delete of a single record still find every record
        if self.action == 'list':
            queryset = queryset.filter(is_used=True)
        return queryset


class ManufacturerProfileViewSet(UserTrackingModelViewSet):
    queryset = ManufacturerProfile.objects.all().order_by('manufacturer_profile_ref')
    serializer_class = ManufacturerProfileSerializer
    permission_classes=[PagePermission]

class DisciplineMasterViewSet(UserTrackingModelViewSet):
    queryset = DisciplineMaster.objects.all().order_by('discipline')
    serializer_class = DisciplineMasterSerializer
    permission_classes=[PagePermission]


class DisciplineMaster1ViewSet(DisciplineMasterViewSet):
    """Master 1 > Discipline 1: the same discipline records, under that screen's own permissions."""
    page_route = 'discipline-1'

    def get_serializer_class(self):
        from core.project_rules import is_auto_project
        if is_auto_project(self.request):       # Project 1101 also shows the Discipline Code
            from .serializers import ProjectDisciplineSerializer
            return ProjectDisciplineSerializer
        return super().get_serializer_class()

    def list(self, request, *args, **kwargs):
        from core.project_rules import is_auto_project
        if is_auto_project(request):
            from .services.project_codes import assign_discipline_codes
            assign_discipline_codes()           # disciplines added since
        return super().list(request, *args, **kwargs)


class ItemCategoryMasterViewSet(UserTrackingModelViewSet):
    queryset = ItemCategoryMaster.objects.all().order_by('item_category')
    serializer_class = ItemCategoryMasterSerializer
    permission_classes=[PagePermission]

class ValueMasterViewSet(UserTrackingModelViewSet):
    """
    Value Master holds ~400k rows, so the list is paged and searched on the server.

    - `?page=N&page_size=M` -> paged response {count, next, previous, results}
      (used by the Value Master screen and the Item Master value search).
    - `?search=text` -> case-insensitive "contains" on description OR abbreviation,
      the same match the screens previously did in the browser.
    - No `page` param -> plain list as before, so existing callers keep working.
    """
    queryset = ValueMaster.objects.all().order_by('item_value_description')
    serializer_class = ValueMasterSerializer
    permission_classes=[PagePermission]
    pagination_class = StandardResultsSetPagination

    def get_queryset(self):
        queryset = super().get_queryset()
        search = (self.request.query_params.get('search') or '').strip()
        if search:
            queryset = queryset.filter(
                Q(item_value_description__icontains=search) |
                Q(item_value_abbreviation__icontains=search)
            ).annotate(
                # Best matches first: exact (0), starts-with (1), contains (2); then alphabetical.
                match_rank=Case(
                    When(Q(item_value_description__iexact=search) |
                         Q(item_value_abbreviation__iexact=search), then=Value(0)),
                    When(Q(item_value_description__istartswith=search) |
                         Q(item_value_abbreviation__istartswith=search), then=Value(1)),
                    default=Value(2),
                    output_field=IntegerField(),
                )
            ).order_by('match_rank', 'item_value_description', 'id')
        return queryset

    def paginate_queryset(self, queryset):
        # Only page when the client asks for it; keeps the old un-paged response otherwise.
        if 'page' not in self.request.query_params:
            return None
        return super().paginate_queryset(queryset)


class AttributeValueSearchViewSet(ValueMasterViewSet):
    """Material Enrichment Update, attribute Value dropdown: search of the complete Value Master (same server paging,
    search and ranking), read-only and under that screen's own permission, so its users do not need access to the
    Value Master screen."""
    page_route = 'item-master-2'
    http_method_names = ['get', 'head', 'options']


class ValueMaster1ViewSet(ValueMasterViewSet):
    """Master 1 > Value Master 1: the same value records (same server paging and search), under that screen's own
    permissions, plus a read-only Status: "Used" when any Classification Value record has the value, else "Not Used".
    Worked out by the database on every request, so it always reflects the current Classification Value data."""
    page_route = 'value-master-1'
    serializer_class = ValueMaster1Serializer

    # EXISTS sub-query: true as soon as one Classification Value record has the value
    IS_USED = Exists(ClassificationValueAttribute.objects.filter(value_id=OuterRef('pk')))

    def get_queryset(self):
        queryset = super().get_queryset()
        if self.action == 'list' and 'page' not in self.request.query_params:
            queryset = queryset.annotate(is_used=self.IS_USED)   # un-paged list: in the same query
        return queryset

    def paginate_queryset(self, queryset):
        # Paged list (the screen): check only the values on this page. Annotating the list itself would also check
        # every skipped row, which slows down the last pages and broad searches (~500k rows).
        page = super().paginate_queryset(queryset)
        if page is not None:
            is_used = dict(ValueMaster.objects.filter(pk__in=[v.pk for v in page])
                           .annotate(is_used=self.IS_USED).values_list('pk', 'is_used'))
            for value in page:
                value.is_used = is_used.get(value.pk, False)
        return page


class ManufacturerReferenceDetailsViewSet(UserTrackingModelViewSet):
    queryset = ManufacturerReferenceDetails.objects.select_related('manufacturer').all().order_by('material_number')
    serializer_class = ManufacturerReferenceDetailsSerializer
    permission_classes=[PagePermission]
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter]
    search_fields = [
        'hers_number',
        'material_number__material_code',
        'manufacturer_part_number',
        'oem_part_number',
        'oem_model_number',
        'oem_serial_number',
        'drawing_number',
        'position_number',
        'tag_number',
        'assembly_number',
        'material_status',
        'manufacturer__manufacturer_name',
        'manufacturer__manufacturer_code',
    ]


    def get_queryset(self):
       qs = super().get_queryset()
       params = self.request.query_params

       # Map serializer/display fields to actual model lookups
       fk_map = {
           'manufacturer_name': 'manufacturer__manufacturer_name',
           'manufacturer_code': 'manufacturer__manufacturer_code',
           'manufacturer_number': 'manufacturer__manufacturer_code',
           'material_number': 'material_number__material_code',
       }

       # Allow filtering by any serializer field passed as query param
       fields = getattr(getattr(self.serializer_class, 'Meta', None), 'fields', []) or []

       for field in fields:
           if field in params:
               value = params.get(field)
               if value is None or value == '':
                   continue

               lookup = fk_map.get(field, field)

               # Use exact match for numeric/id-like fields, icontains for text
               if field in ('id', 'manufacturer', 'created_by', 'modified_by'):
                   try:
                       qs = qs.filter(**{lookup: value})
                   except Exception:
                       continue
               else:
                   try:
                       qs = qs.filter(**{f"{lookup}__icontains": value})
                   except Exception:
                       continue

       return qs



class ManufacturerReferenceDetails1ViewSet(ManufacturerReferenceDetailsViewSet):
    """Master 1 > Manufacturer Reference 1: the same manufacturer reference records (same paging, search
    and filters), under that screen's own permissions."""
    page_route = 'manufacturer-reference-1'

    def _is_auto_project(self):
        from core.project_rules import is_auto_project
        return is_auto_project(self.request)

    def get_queryset(self):
        if self._is_auto_project():             # Project 1101: the references of its own materials
            from .project_search import references
            return references()
        return super().get_queryset()

    def get_serializer_class(self):
        if self._is_auto_project():
            from .project_serializers import ReferenceSerializer
            return ReferenceSerializer
        return super().get_serializer_class()

    @property
    def search_fields(self):
        if self._is_auto_project():
            from .project_search import REFERENCE_FIELDS
            return sorted(set(REFERENCE_FIELDS.values()))
        return ManufacturerReferenceDetailsViewSet.search_fields


class ProjectConfigurationViewSet(UserTrackingModelViewSet):
    queryset = ProjectConfiguration.objects.all().order_by('-created_date')
    serializer_class = ProjectConfigurationSerializer
    permission_classes=[PagePermission]

class NounMasterViewSet(UserTrackingModelViewSet):
    queryset = NounMaster.objects.all().order_by('noun_name')
    serializer_class = NounMasterSerializer
    permission_classes=[PagePermission]


class NounMaster1ViewSet(NounMasterViewSet):
    """Master 1 > Noun Master 1: the same noun records, under that screen's own permissions,
    plus a read-only Status: "Used" when any Classification Master template has the noun, else "Not Used".
    Worked out by the database on every request, so it always reflects the current Classification Master data."""
    page_route = 'noun-master-1'
    serializer_class = NounMaster1Serializer

    def get_queryset(self):
        # one EXISTS sub-query per noun: true as soon as one template has it
        return super().get_queryset().annotate(
            is_used=Exists(ClassificationMaster.objects.filter(noun_id=OuterRef('pk')))
        )


class ModifierMasterViewSet(UserTrackingModelViewSet):
    queryset = ModifierMaster.objects.all().order_by('modifier_name')
    serializer_class = ModifierMasterSerializer
    permission_classes=[PagePermission]


class ModifierMaster1ViewSet(ModifierMasterViewSet):
    """Master 1 > Modifier Master 1: the same modifier records, under that screen's own permissions,
    plus a read-only Status: "Used" when any Classification Master template has the modifier
    as Modifier 1, 2 or 3, else "Not Used".
    Worked out by the database on every request, so it always reflects the current Classification Master data."""
    page_route = 'modifier-master-1'
    serializer_class = ModifierMaster1Serializer

    def get_queryset(self):
        # one EXISTS sub-query per modifier: true as soon as one template has it in any of the three positions
        return super().get_queryset().annotate(
            is_used=Exists(ClassificationMaster.objects.filter(
                Q(modifier1_id=OuterRef('pk')) | Q(modifier2_id=OuterRef('pk')) | Q(modifier3_id=OuterRef('pk'))
            ))
        )


class DownloadTemplate(ModelRoutePermissionMixin, APIView):
    def get_required_action(self, request):
        # blank template = view; full data download = export
        return 'export' if request.data.get('type') == 'data' else 'view'

    def post(self, request):
        try:
            body = request.data
        except:
            body = {}
            

        model_type = body.get("model")
        if not model_type:
            return Response({"error": "Model type is required. Provide 'model' parameter in request body"}, status=400)
        
        request_type = body.get("type", "template")  # template or data

        if model_type in ['template-master', 'classification-master', 'classification-value']:
            wb, filename, error = ModelTemplateHandler.generate_denormalized_workbook(model_type, request_type)
        else:               
            wb, filename, error = ModelTemplateHandler.generate_workbook(model_type, request_type)
        
        if error:
            return Response({"error": error}, status=400)
        
        # Prepare response
        response = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        response['Content-Disposition'] = f'attachment; filename="{filename}"'
        wb.save(response)
        
        return response
    
class UploadTemplate(ModelRoutePermissionMixin, APIView):
    required_action = 'create'

    def post(self, request):
        file = request.FILES.get("file")
        if file is None:
            return Response({"error": "No file uploaded"}, status=400)

        model_type = request.data.get("model")
        if not model_type:
            return Response({"error": "Model type is required. Provide 'model' parameter in request body"}, status=400)
        
        logger.info(f"upload Template: Received upload for model: {model_type} by user: {request.user.username}")

        Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)
        
        # in_progress_jobs = UploadJob.objects.filter(status='processing')
        # if in_progress_jobs.exists():
        #     return Response(
        #         {"error": "You already have an upload in progress. Please wait until it finishes."},
        #         status=status.HTTP_409_CONFLICT  # Conflict
        #     )
        
             
        #cleanup_django_temp_uploads(keep=2)

        upload_path = settings.UPLOAD_DIR / file.name
        with open(upload_path, "wb+") as destination:
            for chunk in file.chunks():
                destination.write(chunk)
        logger.info(f"upload Template in folder: File saved to {upload_path}")

        job = UploadJob.objects.create(model_type=model_type,file=str(upload_path),created_by=request.user,status='pending',report_file='upload')
        
        #process_upload_task.delay(str(job.job_id))
        process_upload_task(str(job.job_id))
        

        return Response({"job_id": job.job_id,"status": "processing"}, status=202)
       
        
class UploadJobStatusView(APIView):
    def get(self, request, job_id):
        try:
            job = UploadJob.objects.get(job_id=job_id)
            return Response({
                "status": job.status,
                "total_rows": job.total_rows,
                "processed_rows": job.processed_rows,
                "success": job.success_count,
                "failed": job.failed_count,
                "error": job.error,
                "report_file": job.report_file,
                "file": job.file
            })
        except UploadJob.DoesNotExist:
            return Response({"error": "Job not found"}, status=404)
        

class downloadDetailReportView(APIView):
    def get(self, request, job_id):
        job = get_object_or_404(UploadJob, job_id=job_id)

        if not job.file:
            raise Http404("Details report not found")

        # try:
        #     file_path = job.report_file  # temp file path
        # except ValueError:
        #     raise Http404("File path is not accessible")

        # if not file_path or not os.path.exists(file_path):
        #      raise Http404("Report file path is invalid or missing")
        
        # if not os.path.exists(file_path):
        #     raise Http404("Report file does not exist")
        if job.report_file == 'upload':
            report_filename = f"upload_report_{job_id}.xlsx"
            report_path = os.path.join(settings.UPLOAD_DIR,report_filename)

            response = FileResponse(
                open(report_path, 'rb'),
                as_attachment=True,
                filename=f"Details_Report_{job_id}.xlsx",
                content_type=(
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            )
        elif job.report_file == 'download':
            report_filename = job.file.split('/')[-1]
            report_path = os.path.join(job.file)  # Assuming the file field stores the full path

            if not os.path.exists(report_path):
                raise Http404("File not found")

            response = FileResponse(
                open(report_path, 'rb'),
                as_attachment=True,
                filename=f"{report_filename}_{job_id}.csv",
                content_type=(
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                )
            )

        return response


#clear upload files from media/uploads/ write api
class ClearUploadFilesView(APIView):
    permission_classes = [IsAdminRole]

    def delete(self, request):
        upload_dir = settings.UPLOAD_DIR
        if not os.path.exists(upload_dir):
            return Response({"message": "Upload directory does not exist."}, status=404)

        deleted_files = []
        for filename in os.listdir(upload_dir):
            file_path = os.path.join(upload_dir, filename)
            try:
                if os.path.isfile(file_path):
                    os.remove(file_path)
                    deleted_files.append(filename)
            except Exception as e:
                logger.error(f"Error deleting file {file_path}: {e}")

        return Response({
            "message": "Upload files cleared.",
            "deleted_files": deleted_files
        })


def source_only_items(exclude_completed_enriched=False):
    """
    ItemSource materials that have a classification template but no ClassificationValue
    record. Their noun/modifiers come from the template (ClassificationMaster).
    exclude_completed_enriched: also drop items already completed in Item Master
    (Item Master's own lists use this).
    """
    # NOT EXISTS (anti-join on the indexed item_code) instead of NOT IN: with ~500k
    # ClassificationValue rows NOT IN cannot be hashed in work_mem and never finishes.
    qs = (
        ItemSource.objects
        .filter(classification_template__isnull=False)
        .exclude(Exists(ClassificationValue.objects.filter(item_code_id=OuterRef('material_code'))))
    )
    if exclude_completed_enriched:
        qs = qs.exclude(Exists(ItemMaster.objects.filter(
            item_code_id=OuterRef('material_code'), classification__isnull=True, isCompleted=True)))
    return qs


def existing_source_items_qs():
    """
    Base queryset for 'existing' mode searches: every ItemSource item, with its template's
    noun/modifiers and its ClassificationValue (if any) loaded for ExistingSourceItemSearchSerializer.
    """
    return (
        ItemSource.objects
        .select_related(
            'classification_template__noun', 'classification_template__modifier1',
            'classification_template__modifier2', 'classification_template__modifier3',
            'uom', 'discipline', 'material_group',
        )
        .prefetch_related('material_code_classification')
        .order_by('material_code')
    )


def source_only_classification_data(item_code, template_id=None):
    """
    ClassificationValue-shaped data for a source-only item (no ClassificationValue record):
    its ItemSource details plus its template's attributes with no values.
    template_id None -> the item's own classification template. Returns None if not found.
    """
    item_qs = ItemSource.objects.select_related('classification_template').filter(material_code=item_code)
    if template_id:
        item_qs = item_qs.filter(classification_template_id=template_id)
    item = item_qs.first()
    if not item or not item.classification_template:
        return None
    template_attrs = ClassificationMasterSerializer(item.classification_template).data['attributes']
    for attr in template_attrs:
        attr['value_details'] = None
    return {
        'id': None,
        'template_id': item.classification_template.template_id,
        'attributes': template_attrs,
        'item_source_details': ItemSourceSerializer(item).data,
        'isCompleted': False,
    }


class TemplateMasterView(UserTrackingModelViewSet):
    queryset = TemplateMaster.objects.all().order_by('-created_date')
    serializer_class = TemplateMasterSerializer
    permission_classes=[PagePermission]

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        # ?include_source=1 -> also list, read-only, the templates existing source items use
        # whose noun/modifier combination has no Template Master row.
        if request.query_params.get('include_source') != '1' or not isinstance(response.data, list):
            return response

        defined = set(TemplateMaster.objects.values_list('noun_id', 'modifier1_id', 'modifier2_id', 'modifier3_id'))
        counts = dict(
            ItemSource.objects.filter(classification_template__isnull=False)
            .values_list('classification_template_id')
            .annotate(n=Count('id'))
        )
        source_templates = (
            ClassificationMaster.objects.filter(template_id__in=counts.keys())
            .select_related('noun', 'modifier1', 'modifier2', 'modifier3')
            .prefetch_related('attributes__attribute')
            .order_by('template_id')
        )
        rows = []
        for cm in source_templates:
            if (cm.noun_id, cm.modifier1_id, cm.modifier2_id, cm.modifier3_id) in defined:
                continue
            row = ClassificationMasterSerializer(cm).data
            row['id'] = f'src-{cm.template_id}'   # unique key for the table, never edited
            row['is_source'] = True
            row['source_item_count'] = counts.get(cm.template_id, 0)
            rows.append(row)
        response.data = list(response.data) + rows
        return response

class ClassificationValueViewSet(UserTrackingModelViewSet):
    queryset = ClassificationValue.objects.all().order_by('-created_date')
    serializer_class = ClassificationValueSerializer
    permission_classes=[PagePermission]

    def get_queryset(self):
        qs = super().get_queryset()

        noun = self.request.query_params.get('noun')
        modifier1 = self.request.query_params.get('modifier1')
        modifier2 = self.request.query_params.get('modifier2')
        modifier3 = self.request.query_params.get('modifier3')
        template_id = self.request.query_params.get('template_id')
        item_code = self.request.query_params.get('item_code')

        if noun:
            qs = qs.filter(noun_id=noun)

        if modifier1:
            qs = qs.filter(modifier1_id=modifier1)
        else:
            qs = qs.filter(modifier1__isnull=True)

        if modifier2:
            qs = qs.filter(modifier2_id=modifier2)
        else:
            qs = qs.filter(modifier2__isnull=True)

        if modifier3:
            qs = qs.filter(modifier3_id=modifier3)
        else:
            qs = qs.filter(modifier3__isnull=True)
        if template_id:
            qs = qs.filter(template_id=template_id)
        if item_code:
            qs = qs.filter(item_code=item_code)


        return qs

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        # Source-only item (no ClassificationValue record): return its template attributes
        # with empty values so the page can still show it.
        item_code = request.query_params.get('item_code')
        if item_code and isinstance(response.data, list) and not response.data:
            data = source_only_classification_data(item_code, request.query_params.get('template_id') or None)
            if data:
                response.data = [data]
        return response

    @action(detail=False, methods=['delete'], url_path='delete-all', permission_classes=[PagePermission])
    def delete_all(self, request):
        try:
            count, _ = ClassificationValue.objects.all().delete()
            return Response(
                {
                    "message": "All classification value records deleted successfully",
                    "deleted_count": count
                },
                status=status.HTTP_200_OK
            )
        except ProtectedError:
            return Response(
                {"detail": "This items is referenced by other records. Please remove those references first."},
                status=status.HTTP_400_BAD_REQUEST
            )
        except IntegrityError:
            return Response(
                {"detail": "This items cannot be deleted due to database constraints."},
                status=status.HTTP_400_BAD_REQUEST
            )


class ClassificationValue1ViewSet(ClassificationValueViewSet):
    """Master 1 > Classification Value 1: the same classification value records (same Noun / Modifier /
    Material Code lookup and delete-all), under that screen's own permissions."""
    page_route = 'classification-value-1'


class ClassificationMasterViewSet(UserTrackingModelViewSet):
    queryset = ClassificationMaster.objects.all().order_by('-created_date')
    serializer_class = ClassificationMasterSerializer
    permission_classes=[PagePermission]

    def get_queryset(self):
        qs = super().get_queryset()

        noun = self.request.query_params.get('noun')
        modifier1 = self.request.query_params.get('modifier1')
        modifier2 = self.request.query_params.get('modifier2')
        modifier3 = self.request.query_params.get('modifier3')

        if noun:
            qs = qs.filter(noun_id=noun)

        if modifier1:
            qs = qs.filter(modifier1_id=modifier1)
        else:
            qs = qs.filter(modifier1__isnull=True)

        if modifier2:
            qs = qs.filter(modifier2_id=modifier2)
        else:
            qs = qs.filter(modifier2__isnull=True)

        if modifier3:
            qs = qs.filter(modifier3_id=modifier3)
        else:
            qs = qs.filter(modifier3__isnull=True)

        return qs

    @action(detail=False, methods=['delete'], url_path='delete-all', permission_classes=[PagePermission])
    def delete_all(self, request):
         try:
            count, _ = ClassificationMaster.objects.all().delete()
            return Response(
                {
                    "message": "All classification records deleted successfully",
                    "deleted_count": count
                },
                status=status.HTTP_200_OK
            )
         except ProtectedError:
              return Response(
                {"detail": "This item is referenced by other records. Please remove those references first."},
                status=status.HTTP_400_BAD_REQUEST
            )
         except IntegrityError:
            return Response(
                {"detail": "This item cannot be deleted due to database constraints."},
                status=status.HTTP_400_BAD_REQUEST
            )


class ClassificationMaster1ViewSet(ClassificationMasterViewSet):
    """Master 1 > Classification Master 1: the same classification master records (same Noun / Modifier
    lookup and delete-all), under that screen's own permissions."""
    page_route = 'classification-master-1'


class ClassificationValueDropdownAPIView(APIView):
    permission_classes = [PagePermission]
    page_route = ['classification-value', 'classification-value-1', 'item-master', 'item-master-2']
    required_action = 'view'

    @staticmethod
    def _apply_filters(qs, prefix, noun, mod1, mod2, mod3):
        """Progressive noun/modifier filters; prefix points at the noun/modifier owner."""
        if noun:
            qs = qs.filter(**{f'{prefix}noun_id': noun})
        for name, val in (('modifier1', mod1), ('modifier2', mod2), ('modifier3', mod3)):
            if val is None:
                continue
            if val == '0':
                qs = qs.filter(**{f'{prefix}{name}__isnull': True})
            else:
                qs = qs.filter(**{f'{prefix}{name}_id': val})
        return qs

    def get(self, request):
        level = request.GET.get('level')
        isItemMaster=request.GET.get('page')
        # Item Master (page=im) and Classification Value (source=1) also list source-only items
        include_source = bool(isItemMaster) or request.GET.get('source') == '1'

        noun = request.GET.get('noun')
        mod1 = request.GET.get('modifier1')
        mod2 = request.GET.get('modifier2')
        mod3 = request.GET.get('modifier3')
        template_id = request.GET.get('template_id')
        if template_id == '0':
            template_id = None

        qs = ClassificationValue.objects.all()

        if isItemMaster:
            qs = qs.filter(isCompleted=False)
        # Material Enrichment (page=im): team members and Team Leaders see only their team's classes
        from workflow.services import allowed_template_ids, class_filter, discipline_scope
        class_q = class_filter(request.user) if isItemMaster else None
        if class_q is not None:
            qs = qs.filter(class_q)
        # ... and discipline Team Leaders only their discipline's materials and classes
        disciplines = discipline_scope(request.user) if isItemMaster else None
        if disciplines is not None:
            qs = qs.filter(item_code__discipline_id__in=disciplines)
        template_ids = allowed_template_ids(request.user) if isItemMaster else None
        # ... and members of an assigned-only team (Mechanical) only the materials their TL assigned to them
        from workflow.services import assigned_only_team
        assigned_user = request.user if isItemMaster and assigned_only_team(request.user) is not None else None
        if assigned_user is not None:
            qs = qs.filter(item_code__assignment__user=assigned_user)

        qs = self._apply_filters(qs, '', noun, mod1, mod2, mod3)
        if template_id:
            qs = qs.filter(template_id=template_id)

        # Source-only materials (ItemSource + template, no ClassificationValue)
        src = None
        if include_source:
            src = self._apply_filters(source_only_items(exclude_completed_enriched=bool(isItemMaster)),
                                      'classification_template__', noun, mod1, mod2, mod3)
            if class_q is not None:
                src = src.filter(class_filter(request.user, 'classification_template__'))
            if disciplines is not None:
                src = src.filter(discipline_id__in=disciplines)
            if assigned_user is not None:
                src = src.filter(assignment__user=assigned_user)
            if template_id:
                src = src.filter(classification_template_id=template_id)

        def merged(cv_fields, src_fields, sort_key):
            """ClassificationValue rows plus source-only rows renamed to the same keys, de-duplicated."""
            rows = {}
            for r in qs.values(*cv_fields).distinct():
                rows.setdefault(tuple(r[f] for f in cv_fields), r)
            if src is not None:
                for r in src.values(*src_fields).distinct():
                    row = {cf: r[sf] for cf, sf in zip(cv_fields, src_fields)}
                    rows.setdefault(tuple(row[f] for f in cv_fields), row)
            return sorted(rows.values(), key=sort_key)

        cm = 'classification_template__'

        # Decide what to return
        if level == 'noun':
            data = merged(['noun_id', 'noun__noun_name'],
                          [f'{cm}noun_id', f'{cm}noun__noun_name'],
                          lambda r: r['noun__noun_name'] or '')

        elif level == 'modifier1':
            data = []
            has_none = qs.filter(modifier1__isnull=True).exists() or (
                src is not None and src.filter(classification_template__modifier1__isnull=True).exists())
            if has_none:
                data.insert(0, {
                    "modifier1_id": 0,
                    "modifier1__modifier_name": "--"
                })
            qs = qs.filter(modifier1__isnull=False)
            if src is not None:
                src = src.filter(classification_template__modifier1__isnull=False)
            data.extend(merged(['modifier1_id', 'modifier1__modifier_name'],
                               [f'{cm}modifier1_id', f'{cm}modifier1__modifier_name'],
                               lambda r: r['modifier1__modifier_name'] or ''))

        elif level == 'modifier2':
            qs = qs.filter(modifier2__isnull=False)
            if src is not None:
                src = src.filter(classification_template__modifier2__isnull=False)
            data = merged(['modifier2_id', 'modifier2__modifier_name'],
                          [f'{cm}modifier2_id', f'{cm}modifier2__modifier_name'],
                          lambda r: r['modifier2__modifier_name'] or '')

        elif level == 'modifier3':
            qs = qs.filter(modifier3__isnull=False)
            if src is not None:
                src = src.filter(classification_template__modifier3__isnull=False)
            data = merged(['modifier3_id', 'modifier3__modifier_name'],
                          [f'{cm}modifier3_id', f'{cm}modifier3__modifier_name'],
                          lambda r: r['modifier3__modifier_name'] or '')

        elif level == 'template':
            data = merged(['template_id'], ['classification_template_id'],
                          lambda r: r['template_id'])

        elif level == 'item_code':
            data = merged(['item_code', 'template_id'], ['material_code', 'classification_template_id'],
                          lambda r: str(r['item_code']))

        else:
            return Response(
                {'error': 'Invalid level'},
                status=400
            )

        # Item Master (page=im) only: every Noun of Noun Master, and Modifiers / Templates also from
        # the Classification Master templates of the selected Noun (even before materials exist).
        # Material codes (item_code) still come from the materials only. Other screens: unchanged.
        if isItemMaster and level in ('noun', 'modifier1', 'modifier2', 'modifier3', 'template'):
            data = self._with_all_nouns_and_templates(level, list(data), noun, mod1, mod2, mod3, class_q,
                                                      template_ids)

        return Response(data)

    def _with_all_nouns_and_templates(self, level, data, noun, mod1, mod2, mod3, class_q=None, template_ids=None):
        # class_q: the user's classes only (workflow.services.class_filter); None = all
        # template_ids: a discipline TL's classes (workflow.services.allowed_template_ids); None = all
        allowed = ClassificationMaster.objects.all() if class_q is None else ClassificationMaster.objects.filter(class_q)
        if template_ids is not None:
            allowed = allowed.filter(template_id__in=template_ids)
        restricted = class_q is not None or template_ids is not None
        if level == 'noun':
            nouns = NounMaster.objects.order_by('noun_name')
            if restricted:
                nouns = nouns.filter(id__in=allowed.values('noun_id'))
            return [{'noun_id': i, 'noun__noun_name': name} for i, name in nouns.values_list('id', 'noun_name')]

        templates = self._apply_filters(allowed, '', noun, mod1, mod2, mod3)
        if level == 'template':
            have = {r['template_id'] for r in data}
            for t in templates.values_list('template_id', flat=True).distinct():
                if t not in have:
                    data.append({'template_id': t})
                    have.add(t)
            return sorted(data, key=lambda r: r['template_id'])

        # Modifier 1/2/3: only the Modifiers related to the selected Noun (and previous Modifiers):
        # those that have materials or a Classification Master template for the selection.
        # "--" is listed when such a template/material has no Modifier at this level.
        id_key, name_key = f'{level}_id', f'{level}__modifier_name'
        valid = {r[id_key] for r in data}
        valid |= set(templates.filter(**{f'{level}__isnull': False}).values_list(f'{level}_id', flat=True))
        if templates.filter(**{f'{level}__isnull': True}).exists():
            valid.add(0)
        related = ModifierMaster.objects.filter(id__in=valid - {0}).order_by('modifier_name')
        rows = [{id_key: 0, name_key: '--', 'valid': True}] if 0 in valid else []
        rows += [{id_key: i, name_key: n, 'valid': True} for i, n in related.values_list('id', 'modifier_name')]
        return rows


class ClassificationMasterDropdownAPIView(APIView):
    permission_classes = [PagePermission]
    page_route = ['classification-master', 'classification-master-1', 'item-search', 'item-master', 'item-master-2']
    required_action = 'view'

    def get(self, request):
        level = request.GET.get('level')

        noun = request.GET.get('noun')
        mod1 = request.GET.get('modifier1')
        mod2 = request.GET.get('modifier2')
        mod3 = request.GET.get('modifier3')        

        qs = ClassificationMaster.objects.all()
        from core.project_rules import is_auto_project
        if is_auto_project(request):
            from library.services.class_master import visible_classes
            qs = visible_classes()      # also the classes added on the Class page

        # Apply filters progressively
        if noun:
            qs = qs.filter(noun_id=noun)
        if mod1:
            qs = qs.filter(modifier1_id=mod1)
        if mod2 and mod2 != '0':
            qs = qs.filter(modifier2_id=mod2)
        if mod3 and mod3 != '0':
            qs = qs.filter(modifier3_id=mod3)        
        

        # Decide what to return
        if level == 'noun':
            data = list(qs.order_by('noun__noun_name').distinct('noun__noun_name').values('noun_id', 'noun__noun_name'))

        elif level == 'modifier1':
            data = []
            if qs.filter(modifier1__isnull=True).exists():
                data.insert(0, {
                    "modifier1_id": 0,
                    "modifier1__modifier_name": "--"
                })
            modifiers = (qs.filter(modifier1__isnull=False)
                        .order_by('modifier1__modifier_name')
                        .values('modifier1_id', 'modifier1__modifier_name')
                        .distinct())     
            data.extend(list(modifiers))        
            

        elif level == 'modifier2':
            data = qs.filter(modifier2__isnull=False).values('modifier2_id','modifier2__modifier_name').order_by('modifier2__modifier_name').distinct()

        elif level == 'modifier3':
            data = qs.filter( modifier3__isnull=False).values('modifier3_id','modifier3__modifier_name').order_by('modifier3__modifier_name').distinct()
        

        else:
            return Response(
                {'error': 'Invalid level'},
                status=400
            )

        return Response(data)
    
class MaterialGroupViewSet(UserTrackingModelViewSet):
    queryset = MaterialGroup.objects.all().order_by('material_group_id')
    serializer_class = MaterialGroupSerializer
    permission_classes=[PagePermission]


class MaterialGroup1ViewSet(MaterialGroupViewSet):
    """Master 1 > Material Group 1: the same material group records, under that screen's own permissions,
    plus a read-only Status: "Used" when any Item Source record has the material group, else "Not Used".
    Worked out by the database on every request, so it always reflects the current Item Source data."""
    page_route = 'material-group-1'
    serializer_class = MaterialGroup1Serializer

    def get_queryset(self):
        # one EXISTS sub-query per material group: true as soon as one Item Source row has it
        return super().get_queryset().annotate(
            is_used=Exists(ItemSource.objects.filter(material_group_id=OuterRef('pk')))
        )


class ItemSourceViewSet(UserTrackingModelViewSet):
    queryset = ItemSource.objects.select_related('uom', 'discipline', 'material_group').order_by('material_code')
    serializer_class = ItemSourceSerializer
    permission_classes=[PagePermission]
    pagination_class = StandardResultsSetPagination
    filter_backends = [SearchFilter]    
    search_fields =  [ 'material_code',
            'short_desc',
            'material_group__material_desc',
            'basic_text',
            'internal_comments',
            'inspection_text',
            'po_text']
    
    @action(detail=False, methods=['delete'], url_path='delete-all', permission_classes=[PagePermission])
    def delete_all(self, request):
        try:
            count, _ = ItemSource.objects.all().delete()
            return Response(
            {
                "message": "All item soure records deleted successfully",
                "deleted_count": count
            },
            status=status.HTTP_200_OK
        )
        except ProtectedError:
            return Response(
                {"detail": "This item is referenced by other records. Please remove those references first."},
                status=status.HTTP_400_BAD_REQUEST
            )
        except IntegrityError:
            return Response(
                {"detail": "This item cannot be deleted due to database constraints."},
                status=status.HTTP_400_BAD_REQUEST
            )


class ItemSource1ViewSet(ItemSourceViewSet):
    """Master 1 > Client Source Data (route item-source-1): the same item source records (same paging, search and delete-all),
    under that screen's own permissions."""
    page_route = 'item-source-1'
        

class ItemMasterViewSet(UserTrackingModelViewSet):
    queryset = ItemMaster.objects.all() .order_by('-created_date')
    serializer_class = ItemMasterSerializer
    permission_classes = [PagePermission]

    def get_queryset(self):
        return (
            ItemMaster.objects
            # linked items: completion lives on the ClassificationValue;
            # source-only items (no ClassificationValue): on ItemMaster.isCompleted
            .filter(Q(classification__isCompleted=False) |
                    Q(classification__isnull=True, isCompleted=False))
            .order_by('-created_date')
        )

class ItemMasterDropdownAPIView(APIView):
    permission_classes = [PagePermission]
    page_route = ['item-master', 'item-master-2']
    required_action = 'view'

    def get(self, request):        
        item_code = request.GET.get('item_code')
        template_id = request.GET.get('template_id')
        noun = request.GET.get('noun')
        mod1 = request.GET.get('modifier1')
        mod2 = request.GET.get('modifier2')
        mod3 = request.GET.get('modifier3')
        
        if not item_code:
                return Response({'error': 'item_code is required'}, status=status.HTTP_400_BAD_REQUEST)
        # team members and Team Leaders: only materials of their team's classes
        # ... and discipline Team Leaders only materials of their discipline
        from workflow.services import material_refusal
        refusal = material_refusal(request.user, item_code, template_id)
        if refusal:
            return Response({'error': refusal}, status=status.HTTP_403_FORBIDDEN)

        source_qs = ClassificationValue.objects.filter(item_code=item_code, template_id=template_id)
        
        # Apply filters progressively
        if noun:
            source_qs = source_qs.filter(noun_id=noun)
        if mod1:
            source_qs = source_qs.filter(modifier1_id=mod1)
        if mod2 and mod2 != '0':
            source_qs = source_qs.filter(modifier2_id=mod2)
        if mod3 and mod3 != '0':
            source_qs = source_qs.filter(modifier3_id=mod3)
        
        source_qs = source_qs.first()

        if source_qs:
            classification_data = ClassificationValueSerializer(source_qs).data
        else:
            # Source-only item: no ClassificationValue record
            classification_data = source_only_classification_data(item_code, template_id)

        source_mf_qa=ManufacturerReferenceDetails.objects.filter(material_number=item_code)
        enriched_qa=ItemMaster.objects.filter(item_code=item_code, template_id=template_id).first()        
        enrished_mf_qa=ItemMasterManufacturerReference.objects.filter(            
            ItemMaster_id=enriched_qa.id
        ) if enriched_qa else ItemMasterManufacturerReference.objects.none()
        return Response({
            "classification_data":  classification_data,
            "classification_mf_data": ManufacturerReferenceDetailsSerializer(source_mf_qa, many=True).data,
            "enriched_data": ItemMasterSerializer(enriched_qa).data if enriched_qa else None,
            "enriched_mf_data": ItemMasterManufacturerReferenceSerializer(enrished_mf_qa, many=True).data
        })
    
    @staticmethod
    def _mark_completed(item_master, classification_id):
        """Flag the item as enriched-complete (see library/services/item_master_writer.py)."""
        from .services.item_master_writer import mark_completed
        mark_completed(item_master, classification_id)

    def put(self, request):
        enriched_data = request.data.get('enriched_data')
        enriched_mf_data = request.data.get('enriched_mf_data')
        isenrichedCompleted =request.data.get('isenrichedCompleted')


        if not enriched_data:
                return Response({'error': 'enriched data and enrished manufacture reference are required'}, status=status.HTTP_400_BAD_REQUEST)
        # Employee -> Team Leader approval (workflow app): with WORKFLOW_ENFORCED on, only admins and Team
        # Leaders write the material record directly; employees use Save / Submit (workflow/requests/save/).
        # With the flag off (default) nothing changes.
        from workflow.services import direct_save_refusal
        refusal = direct_save_refusal(request.user)
        if refusal:
            return Response({'error': refusal}, status=status.HTTP_403_FORBIDDEN)
        from workflow.services import material_refusal
        refusal = material_refusal(request.user, enriched_data.get('item_code'), enriched_data.get('template_id'))
        if refusal:
            return Response({'error': refusal}, status=status.HTTP_403_FORBIDDEN)
        # another open copy of Material Enrichment Update is editing this material (edit_lock.py)
        from .edit_lock import save_conflict
        conflict = save_conflict(request, enriched_data.get('item_code'))
        if conflict:
            return conflict
        # create / update the record: library/services/item_master_writer.py (same code as before)
        from .services.item_master_writer import save_enrichment
        data, http_status = save_enrichment(enriched_data, enriched_mf_data, isenrichedCompleted, request.user.id)
        return Response(data, status=http_status)
      
    
class StartDownloadData(ModelRoutePermissionMixin, APIView):
    def get_required_action(self, request):
        return 'export' if request.data.get('type') == 'data' else 'view'

    def post(self, request):
        try:
            body = request.data
        except:
            body = {}
            

        model_type = body.get("model")
        if not model_type:
            return Response({"error": "Model type is required. Provide 'model' parameter in request body"}, status=400)
        
        request_type = body.get("type", "template")  # template or data

        Path(settings.DOWNLOAD_DIR).mkdir(parents=True, exist_ok=True)

        # if model_type in ['template-master', 'classification-master', 'classification-value']:
        #     wb, filename, error = ModelTemplateHandler.generate_denormalized_workbook(model_type, request_type)
        # else:               
        #     wb, filename, error = ModelTemplateHandler.generate_workbook(model_type, request_type)
        
        # if error:
        #     return Response({"error": error}, status=400)
        
        # # Prepare response
        # response = HttpResponse(
        #     content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        # )
        # response['Content-Disposition'] = f'attachment; filename="{filename}"'
        # wb.save(response)
        
        # return response
        config = MODEL_CONFIG[model_type]
        filename = config["filename"]
        download_path = settings.DOWNLOAD_DIR / filename

        job = UploadJob.objects.create(model_type=model_type,file=str(download_path),created_by=request.user,status='pending',report_file='download')
        
        #process_download_task.delay(str(job.job_id),model_type,request_type)
        process_download_task(str(job.job_id),model_type,request_type)
        

        return Response({"job_id": job.job_id,"status": "processing"}, status=202)


class DataSourceMasterViewSet(UserTrackingModelViewSet):
    queryset = DataSourceMaster.objects.all().order_by('dataSource_value')
    serializer_class = DataSourceMasterSerializer
    permission_classes=[PagePermission]


class DataSourceMaster1ViewSet(DataSourceMasterViewSet):
    """Master 1 > Data Source 1: the same data source records, under that screen's own permissions."""
    page_route = 'data-source-1'


class dynamic_fuzzy_search(APIView):
   
   class StandardResultsSetPagination(PageNumberPagination):
        page_size = 50  # Default 50 records per page
        page_size_query_param = 'page_size'
        max_page_size = 200
   
   @staticmethod
   def get_lookup(field, operator):
    if operator == 'equals':
        return field
    elif operator == 'contains':
        return f"{field}__icontains"
    elif operator == 'startswith':
        return f"{field}__istartswith"
    elif operator == 'endswith':
        return f"{field}__iendswith"
    elif operator == 'gt':
        return f"{field}__gt"
    elif operator == 'lt':
        return f"{field}__lt"
    else:
        return f"{field}__icontains"
    
   def post(self, request):     
        filters = request.data.get('filters', [])
        if not isinstance(filters, list):
            return Response({"error": "Filters must be a list"}, status=status.HTTP_400_BAD_REQUEST)

        # Get all rows
        qs = ManufacturerReferenceDetails.objects.select_related('manufacturer').all()
        results = []

        for obj in qs:
            score_total = 0
            count = 0

            for f in filters:
                field = f.get("field")
                operator = f.get("operator")
                value = str(f.get("value", "")).strip().lower()
                obj_value = str(getattr(obj, field, "")).strip().lower()

                if operator == "contains":
                    score = fuzz.partial_ratio(value, obj_value)
                elif operator == "=":
                    score = 100 if value == obj_value else 0
                elif operator == ">":
                    try:
                        score = 100 if float(obj_value) > float(value) else 0
                    except:
                        score = 0
                elif operator == "<":
                    try:
                        score = 100 if float(obj_value) < float(value) else 0
                    except:
                        score = 0
                else:
                    score = 0

                score_total += score
                count += 1

            match_percentage = score_total / count if count else 0

            if match_percentage >= 70:
                obj.match_percentage = round(match_percentage, 2)
                results.append(obj)

        # Serialize results
        paginator = self.StandardResultsSetPagination()
        page = paginator.paginate_queryset(results, request)
        serializer = ManufacturerReferenceDetailsFuzzySerializer(page, many=True)
        data = serializer.data

        # Add match_percentage to each serialized item
        for i, item in enumerate(data):
            item['match_percentage'] = results[i].match_percentage

        return paginator.get_paginated_response(data)
   
class dynamic_fuzzy_search_v1(APIView):

    class StandardResultsSetPagination(PageNumberPagination):
        page_size = 50
        page_size_query_param = 'page_size'
        max_page_size = 200

    @staticmethod
    def get_lookup(field, operator):
        """Return Django ORM filter lookup"""
        if operator == 'equals':
            return field
        elif operator == 'contains':
            return f"{field}__icontains"
        elif operator == 'startswith':
            return f"{field}__istartswith"
        elif operator == 'endswith':
            return f"{field}__iendswith"
        elif operator == 'gt':
            return f"{field}__gt"
        elif operator == 'lt':
            return f"{field}__lt"
        else:
            return f"{field}__icontains"
        
    @staticmethod    
    def calculate_score(search_value, obj_value):
        if not obj_value:
            return 0
        search_value = search_value.lower().lstrip("0")
        obj_value = obj_value.lower().lstrip("0")
        dist = distance(search_value, obj_value)
        max_len = max(len(search_value), len(obj_value))
        if max_len == 0:
            return 0
        return round((1 - dist / max_len) * 100, 2)

    def post(self, request):
        filters = request.data.get('filters', [])
        if not isinstance(filters, list):
            return Response({"error": "Filters must be a list"}, status=status.HTTP_400_BAD_REQUEST)

        # ✅ ForeignKey mapping FIX
        foreign_key_fields = {
           "manufacturer_name": "manufacturer__manufacturer_name",
            "manufacturer_code": "manufacturer__manufacturer_code",
            "assembly_number": "assembly_number",
            "material_number": "material_number__material_code"
        }

        # 1️⃣ ORM pre-filter (LIKE SQL)
        q_objects = Q()
        for f in filters:
            field = f.get("field")
            operator = f.get("operator")
            value = f.get("value", "")

            field_name = foreign_key_fields.get(field, field)

            if operator == "contains":
                q_objects &= Q(**{self.get_lookup(field_name, operator): value})

            elif operator == "=":
                q_objects &= Q(**{self.get_lookup(field_name, "equals"): value})

            elif operator == ">":
                try:
                    q_objects &= Q(**{self.get_lookup(field_name, "gt"): float(value)})
                except:
                    continue

            elif operator == "<":
                try:
                    q_objects &= Q(**{self.get_lookup(field_name, "lt"): float(value)})
                except:
                    continue

        # 2️⃣ Fetch candidates (like SQL result set)
        qs = ManufacturerReferenceDetails.objects.select_related(
            'manufacturer', 'material_number'
        ).filter(q_objects)[:1000]

        # 3️⃣ Fuzzy scoring (ONLY for 'contains' fields)
        results = []

        for obj in qs:
            score_total = 0
            count = 0

            for f in filters:
                field = f.get("field")
                operator = f.get("operator")
                value = str(f.get("value", "") or "").strip().lower()                

                # ✅ ONLY score "contains"
                if operator != "contains" or not value:
                    continue

                # Handle ForeignKey values properly
                if field == "material_number":
                    obj_value = str(getattr(obj.material_number, "material_code", "") or "").lower()
                elif field == "manufacturer_name":
                    obj_value = str(getattr(obj.manufacturer, "manufacturer_name", "") or "").lower()
                elif field == "manufacturer_code":
                    obj_value = str(getattr(obj.manufacturer, "manufacturer_code", "") or "").lower()              
                elif field == "manufacturer":
                    obj_value = str(getattr(obj.manufacturer, "name", "") or "").lower()
                else:
                    obj_value = str(getattr(obj, field, "") or "").strip().lower()

                # ✅ Normalize numbers (avoid leading zero issue)
                value = value.lstrip("0")
                obj_value = obj_value.lstrip("0")

                if not obj_value:
                    score = 0
                else:
                    score = self.calculate_score(value, obj_value)

                score_total += score
                count += 1

            match_percentage = score_total / count if count else 0
            obj.match_percentage = round(match_percentage, 2)

            results.append(obj)

        # ✅ SORT instead of FILTER (IMPORTANT FIX)
        results = sorted(results, key=lambda x: x.match_percentage, reverse=True)

        page_number = int(request.query_params.get('page', 1))
        page_size = int(request.query_params.get('page_size', 50))
        start = (page_number - 1) * page_size
        end = start + page_size
        paginated_results = results[start:end]

        # 4️⃣ Pagination
        # paginator = self.StandardResultsSetPagination()
        # page = paginator.paginate_queryset(results, request, view=self)
        serializer = ManufacturerReferenceDetailsFuzzySerializer(paginated_results, many=True)
        data = serializer.data

        # attach match %
        for i, item in enumerate(data):
            item['match_percentage'] = paginated_results[i].match_percentage

        # return paginator.get_paginated_response(data)
        return Response({
            "count": len(results),
            "next": None,
            "previous": None,
            "results": serializer.data
        })
    
class Levenshtein(Func):
    function = 'levenshtein'
    output_field = IntegerField()

class dynamic_fuzzy_search_v2(APIView):

    class StandardResultsSetPagination(PageNumberPagination):
        page_size = 50
        page_size_query_param = 'page_size'
        max_page_size = 200

    @staticmethod
    def get_lookup(field, operator):
        """Return Django ORM lookup dynamically"""
        lookup_map = {
            '=': field,
            'equals': field,
            'contains': f"{field}__icontains",
            'startswith': f"{field}__istartswith",
            'endswith': f"{field}__iendswith",
            '>': f"{field}__gt",
            '<': f"{field}__lt",
        }
        return lookup_map.get(operator, f"{field}__icontains")  # default fallback

    def post(self, request):
        table = request.data.get("table")
        if table != "manufacturer_reference":
            return Response({"error": "Unsupported table"}, status=400)

        filters = request.data.get("filters", [])

        if not isinstance(filters, list):
            return Response({"error": "Filters must be a list"}, status=400)

        # Map logical fields to actual DB fields
        foreign_key_fields = {
            "manufacturer_name": "manufacturer__manufacturer_name",
            "manufacturer_code": "manufacturer__manufacturer_code",
            "assembly_number": "assembly_number",
            "material_number": "material_number__material_code",
            "manufacturer_part_number": "manufacturer_part_number",
            "hers_number": "hers_number"
        }

        # ----------------------------
        # 1️⃣ Structured Filters
        # ----------------------------
        q_objects = Q()
        fuzzy_filters = []

        for f in filters:
            field = f.get("field")
            operator = f.get("operator", "=")
            value = f.get("value")
            if not field or value is None:
                continue

            field_name = foreign_key_fields.get(field, field)

            # If this is the fuzzy field, save it for Levenshtein
            if field == "manufacturer_part_number":
                fuzzy_filters.append(value)
                continue

            # Normal filter
            lookup = self.get_lookup(field_name, operator)
            try:
                q_objects &= Q(**{lookup: value})
            except Exception:
                continue  # skip invalid filters

        qs = ManufacturerReferenceDetails.objects.select_related(
            'manufacturer', 'material_number'
        ).filter(q_objects)

        # ----------------------------
        # 2️⃣ Apply Levenshtein for manufacturer_part_number
        # ----------------------------
        for search_value in fuzzy_filters:          

            qs = qs.annotate(
                            field_value=Lower(F('manufacturer_part_number')),
                            search_val=Value(search_value.lower())
                        ).annotate(
                            dist=Levenshtein(F('field_value'), F('search_val')),
                            max_len=Greatest(Length(F('field_value')), Length(F('search_val'))),
                            match_percentage=ExpressionWrapper(
                                (1 - F('dist') * 1.0 / F('max_len')) * 100,
                                output_field=FloatField()
                            )
                        ).filter(match_percentage__gte=30).order_by('-match_percentage')

        # ----------------------------
        # 3️⃣ Pagination
        # ----------------------------
        paginator = self.StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = ManufacturerReferenceDetailsFuzzySerializer(page, many=True)

        # Attach match_percentage if applicable
        if fuzzy_filters:
            for i, item in enumerate(serializer.data):
                item['match_percentage'] = round(
                    getattr(page[i], 'match_percentage', 0), 2
                )

        return paginator.get_paginated_response(serializer.data)
    
class dynamic_fuzzy_search_v3(APIView):

    class StandardResultsSetPagination(PageNumberPagination):
        page_size = 50
        page_size_query_param = 'page_size'
        max_page_size = 200

    @staticmethod
    def get_lookup(field, operator):
        """Return Django ORM lookup dynamically"""
        lookup_map = {
            '=': f"{field}__iexact",        # ✅ FIX
            'equals': f"{field}__iexact",   # ✅ FIX
            'contains': f"{field}__icontains",
            'startswith': f"{field}__istartswith",
            'endswith': f"{field}__iendswith",
            '>': f"{field}__gt",
            '<': f"{field}__lt",
        }
        return lookup_map.get(operator, f"{field}__icontains")  # default fallback

    def post(self, request):
        from core.project_rules import is_auto_project
        if is_auto_project(request):
            from library.project_search import search_references
            return search_references(self, request)
        table = request.data.get("table")
        if table != "manufacturer_reference":
            return Response({"error": "Unsupported table"}, status=400)

        filters = request.data.get("filters", [])

        if not isinstance(filters, list):
            return Response({"error": "Filters must be a list"}, status=400)

        # Map logical fields to actual DB fields
        foreign_key_fields = {
            "manufacturer_name": "manufacturer__manufacturer_name",
            "manufacturer_code": "manufacturer__manufacturer_code",
            "assembly_number": "assembly_number",
            "material_number": "material_number__material_code",
            "manufacturer_part_number": "manufacturer_part_number",
            "hers_number": "hers_number"
        }

        # ----------------------------
        # 1️⃣ Apply structured filters + collect fuzzy candidates
        # ----------------------------
        q_objects = Q()
        fuzzy_candidates = []

        for f in filters:
            field = f.get("field")
            operator = f.get("operator", "=")
            value = f.get("value")
            if not field or value is None:
                continue

            field_name = foreign_key_fields.get(field, field)

            # Only fuzzy search for 'contains' operator on string fields
            if operator.lower() == 'fuzzy':
                fuzzy_candidates.append((field_name, value))
                continue

            # Normal filter for other operators
            lookup = self.get_lookup(field_name, operator)
            try:
                q_objects &= Q(**{lookup: value})
            except Exception:
                continue  # skip invalid filters

        # data_mode: 'enriched' -> Item Master manufacturer references,
        # anything else (incl. missing) -> existing source references (default)
        is_enriched = request.data.get("data_mode") == "enriched"
        model = ItemMasterManufacturerReference if is_enriched else ManufacturerReferenceDetails
        result_serializer = ItemMasterManufacturerReferenceSerializer if is_enriched else ManufacturerReferenceDetailsSerializer

        qs = model.objects.select_related(
            'manufacturer', 'material_number'
        ).filter(q_objects)

        # ----------------------------
        # 2️⃣ Apply fuzzy search for 'contains'
        # ----------------------------
        for field_name, search_value in fuzzy_candidates:
            qs = qs.annotate(
                field_value=Lower(Trim(F(field_name))),
                search_val=Value(search_value.lower())
            ).annotate(
                dist=Levenshtein(F('field_value'), F('search_val')),
                max_len=Greatest(Length(F('field_value')), Length(F('search_val'))),
                match_percentage=ExpressionWrapper(
                    (1 - F('dist') * 1.0 / F('max_len')) * 100,
                    output_field=FloatField()
                )
            ).filter(match_percentage__gte=30).order_by('-match_percentage')

        # ----------------------------
        # 3️⃣ Pagination
        # ----------------------------
        paginator = self.StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request, view=self)
        serializer = result_serializer(page, many=True)

        # Attach match_percentage only if fuzzy search applied
        if fuzzy_candidates:
            for i, item in enumerate(serializer.data):
                item['match_percentage'] = round(
                    getattr(page[i], 'match_percentage', 0), 2
                )
        else:
            # Optional: set to None or skip
            for i, item in enumerate(serializer.data):
                item['match_percentage'] = 100.00

        return paginator.get_paginated_response(serializer.data)
    
class DynamicItemFuzzySearch(APIView):

    class StandardResultsSetPagination(PageNumberPagination):
        page_size = 50
        page_size_query_param = 'page_size'
        max_page_size = 200

    @staticmethod
    def get_lookup(field, operator):
        lookup_map = {
            '=': f"{field}__iexact",        # ✅ FIX
            'equals': f"{field}__iexact",   # ✅ FIX
            'contains': f"{field}__icontains",
            'startswith': f"{field}__istartswith",
            'endswith': f"{field}__iendswith",
            '>': f"{field}__gt",
            '<': f"{field}__lt",
        }
        return lookup_map.get(operator, f"{field}__icontains")

    def post(self, request):
        from core.project_rules import is_auto_project
        if is_auto_project(request):
            from library.project_search import search_items
            return search_items(self, request)
        filters = request.data.get("filters", [])

        if not isinstance(filters, list):
            return Response({"error": "Filters must be a list"}, status=400)

        # ----------------------------
        # 🔗 Field Mapping (IMPORTANT)
        # ----------------------------
        field_map = {
            "item_code": "item_code__material_code",
            "short_desc": "short_desc",
            "basic_text": "basic_text",
            "internal_comments": "internal_comments",
            "inspection_text": "inspection_text",
            "po_text": "po_text",

            # FK fields
            "noun": "noun__noun_name",
            "modifier1": "modifier1__modifier_name",
            "modifier2": "modifier2__modifier_name",
            "modifier3": "modifier3__modifier_name",
            "uom": "uom__uom_code",
            "discipline": "discipline__discipline",
        }

        # data_mode: 'enriched' -> ItemMaster (only when the toggle asks for it),
        # anything else (incl. missing) -> existing source items: every ItemSource row, with
        # noun/modifiers from its classification template (covers items with and without
        # a ClassificationValue record)
        is_existing = request.data.get("data_mode") != "enriched"
        if is_existing:
            field_map = {
                **field_map,
                "item_code": "material_code",
                "noun": "classification_template__noun__noun_name",
                "modifier1": "classification_template__modifier1__modifier_name",
                "modifier2": "classification_template__modifier2__modifier_name",
                "modifier3": "classification_template__modifier3__modifier_name",
            }

        q_objects = Q()
        fuzzy_candidates = []

        # ----------------------------
        # 1️⃣ Apply Filters
        # ----------------------------
        for f in filters:
            field = f.get("field")
            operator = f.get("operator", "=")
            value = f.get("value")

            if not field or value is None:
                continue

            field_name = field_map.get(field, field)

            if operator.lower() == 'fuzzy':
                fuzzy_candidates.append((field_name, value))
                continue

            lookup = self.get_lookup(field_name, operator)

            try:
                q_objects &= Q(**{lookup: value})
            except Exception:
                continue

        if is_existing:
            qs = existing_source_items_qs().filter(q_objects)
        else:
            qs = ItemMaster.objects.select_related(
                'noun', 'modifier1', 'modifier2', 'modifier3',
                'uom', 'discipline', 'material_group', 'item_code'
            ).prefetch_related(
                'attributes', 'ItemMaster_references'
            ).filter(q_objects)

        # ----------------------------
        # 2️⃣ Apply Fuzzy Search
        # ----------------------------
        for field_name, search_value in fuzzy_candidates:
            qs = qs.annotate(
                field_value=Lower(Trim(F(field_name))),
                search_val=Value(search_value.lower())
            ).annotate(
                dist=Levenshtein(F('field_value'), F('search_val')),
                max_len=Greatest(
                    Length(F('field_value')),
                    Length(F('search_val'))
                ),
                match_percentage=ExpressionWrapper(
                    (1 - F('dist') * 1.0 / F('max_len')) * 100,
                    output_field=FloatField()
                )
            ).filter(
                match_percentage__gte=30
            ).order_by('-match_percentage')

        # ----------------------------
        # 3️⃣ Pagination
        # ----------------------------
        paginator = self.StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request, view=self)

        if is_existing:
            serializer = ExistingSourceItemSearchSerializer(page, many=True)
        else:
            serializer = ItemMasterSerializer(page, many=True)

        # Attach match %
        if fuzzy_candidates:
            for i, item in enumerate(serializer.data):
                item['match_percentage'] = round(
                    getattr(page[i], 'match_percentage', 0), 2
                )
        else:
            for item in serializer.data:
                item['match_percentage'] = 100.00

        return paginator.get_paginated_response(serializer.data)


class SearchExcelExportMixin:
    """
    Excel export for an advanced-search view. Mix in before the search view:
    the search's post() runs as-is (filters, fuzzy, data_mode); only its
    pagination is overridden so a single page holds every matching record.
    Subclasses set export_columns [(header, result_key), ...], sheet and filename.
    """
    class StandardResultsSetPagination(PageNumberPagination):
        page_size = 100000            # single page = all results
        page_size_query_param = None  # client cannot override
        max_page_size = 100000

    export_columns = []
    export_sheet_title = 'Results'
    export_filename = 'Search_Results.xlsx'

    def post(self, request):
        response = super().post(request)
        if response.status_code != 200:
            return response  # pass validation errors through unchanged

        is_fuzzy = any(
            str(f.get('operator', '')).lower() == 'fuzzy'
            for f in (request.data.get('filters') or []) if isinstance(f, dict)
        )

        wb = Workbook()
        ws = wb.active
        ws.title = self.export_sheet_title
        headers = [header for header, _ in self.export_columns]
        ws.append((['Matching (%)'] if is_fuzzy else []) + headers)
        for r in response.data['results']:
            row = [r.get(key) for _, key in self.export_columns]
            ws.append(([round(r.get('match_percentage') or 0)] if is_fuzzy else []) + row)

        out = HttpResponse(
            content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
        )
        out['Content-Disposition'] = f'attachment; filename="{self.export_filename}"'
        wb.save(out)
        return out


class ItemSearchExcelExport(SearchExcelExportMixin, DynamicItemFuzzySearch):
    """Excel export of the Item Master advanced search (columns as shown in the UI)."""
    permission_classes = [PagePermission]
    page_route = ['advanced-search']
    required_action = 'export'
    export_sheet_title = 'Item Master'
    export_filename = 'Item_Master_Search.xlsx'
    export_columns = [
        ('Material Code', 'item_code'),
        ('Short Description', 'short_desc'),
        ('Material Group', 'material_group_description'),
        ('Company Code', 'company_code'),
        ('UOM', 'uom_description'),
        ('Template ID', 'template_id'),
        ('PO Text', 'po_text'),
    ]


class ManufacturerSearchExcelExport(SearchExcelExportMixin, dynamic_fuzzy_search_v3):
    """Excel export of the Manufacturer Reference advanced search (columns as shown in the UI)."""
    permission_classes = [PagePermission]
    page_route = ['advanced-search']
    required_action = 'export'
    export_sheet_title = 'Manufacturer Reference'
    export_filename = 'Manufacturer_Reference_Search.xlsx'
    export_columns = [
        ('HERS Number', 'hers_number'),
        ('Material Code', 'material_number'),
        ('Manufacturer Number', 'manufacturer_number'),
        ('Manufacturer Part Number', 'manufacturer_part_number'),
        ('OEM Part Number', 'oem_part_number'),
        ('OEM Model', 'oem_model_number'),
        ('OEM Serial', 'oem_serial_number'),
        ('Drawing Number', 'drawing_number'),
        ('Position Number', 'position_number'),
        ('Tag Number', 'tag_number'),
        ('Assembly Number', 'assembly_number'),
        ('Status', 'material_status'),
        ('Manufacturer Name', 'manufacturer_name'),
    ]


class LongTextSearch(DynamicItemFuzzySearch):
    """Long Text Search screen: the item search (filters, Existing/Enriched data_mode), own page permission."""
    permission_classes = [PagePermission]
    page_route = ['long-text-search']
    required_action = 'view'  # POST here is a search, not a create


class LongTextSearchExcelExport(ItemSearchExcelExport):
    """Excel export of the Long Text Search screen (same columns as its grid)."""
    page_route = ['long-text-search']
    export_sheet_title = 'Long Text'
    export_filename = 'Long_Text_Search.xlsx'


class ItemMasterAttributeValuesAPIView(APIView):
    """
    API to get all unique attribute values from ItemMaster items
    filtered by template_id and attribute_id.
    """
    permission_classes = [PagePermission]
    page_route = ['item-search', 'item-master', 'item-master-2']
    required_action = 'view'

    def get(self, request):
        template_id = request.GET.get('template_id')
        attribute_id = request.GET.get('attribute_id')

        if not template_id:
            return Response({'error': 'template_id is required'}, status=status.HTTP_400_BAD_REQUEST)
        if not attribute_id:
            return Response({'error': 'attribute_id is required'}, status=status.HTTP_400_BAD_REQUEST)

        from core.project_rules import is_auto_project
        if is_auto_project(request):
            from library.project_search import attribute_values
            return Response(attribute_values(template_id, attribute_id))

        # data_mode: 'enriched' -> ItemMaster attributes (only when the toggle asks for it),
        # anything else (incl. missing) -> existing source ClassificationValue attributes
        if request.GET.get('data_mode') != 'enriched':
            source_attributes = ClassificationValueAttribute.objects.filter(
                template__template_id=template_id,
                attribute_id=attribute_id,
                value__isnull=False
            )
        else:
            # Get all ItemMaster records for the given template
            item_master_ids = ItemMaster.objects.filter(
                template_id=template_id
            ).values_list('id', flat=True)

            source_attributes = ItemMasterAttribute.objects.filter(
                template_id__in=item_master_ids,
                attribute_id=attribute_id,
                value__isnull=False
            )

        # Get unique values filtered by template and attribute
        attribute_values = (
            source_attributes
            .select_related('value')
            .values('value__id', 'value__item_value_abbreviation', 'value__item_value_description')
            .distinct()
            .order_by('value__item_value_description')
        )

        data = [
            {
                'id': av['value__id'],
                'abbreviation': av['value__item_value_abbreviation'],
                'description': av['value__item_value_description']
            }
            for av in attribute_values
        ]

        return Response(data)


class AttributeValueCountsAPIView(APIView):
    """
    Material Enrichment Update, attribute Value dropdown: the values already stored for ONE attribute in ONE
    class (template = Noun + Modifiers), with the number of Material Numbers that have each value.

    GET ?template_id=&attribute_id= -> [{id, item_value_description, item_value_abbreviation, material_count}]

    A Material Number is counted for a value when its Existing (ClassificationValue) or Enriched (ItemMaster)
    record has it; the same value in both records counts once.
    Most used first; placeholders ('---', 'NA', ...) last.
    """
    permission_classes = [PagePermission]
    page_route = ['item-master-2']
    required_action = 'view'

    VALUE_FIELDS = ('value_id', 'value__item_value_description', 'value__item_value_abbreviation')

    def get(self, request):
        try:
            template_id = int(request.GET.get('template_id', ''))
            attribute_id = int(request.GET.get('attribute_id', ''))
        except ValueError:
            return Response({'error': 'template_id and attribute_id are required numbers'},
                            status=status.HTTP_400_BAD_REQUEST)

        scope = {'template__template_id': template_id, 'attribute_id': attribute_id, 'value__isnull': False}
        existing = ClassificationValueAttribute.objects.filter(**scope)
        # enriched records whose material does not already have the same value in its existing record
        enriched = ItemMasterAttribute.objects.filter(**scope).exclude(Exists(existing.filter(
            value_id=OuterRef('value_id'), template__item_code_id=OuterRef('template__item_code_id'))))

        # Value Master holds duplicates: the same description + abbreviation is one entry, with the most used id
        merged = {}
        for source in (existing, enriched):
            rows = (source.order_by().values(*self.VALUE_FIELDS)
                    .annotate(materials=Count('template__item_code', distinct=True)))
            for value_id, description, abbreviation, materials in rows.values_list(*self.VALUE_FIELDS, 'materials'):
                ids = merged.setdefault((description or '', abbreviation or ''), {})
                ids[value_id] = ids.get(value_id, 0) + materials

        data = [{
            'id': min(ids, key=lambda value_id: (-ids[value_id], value_id)),
            'item_value_description': description,
            'item_value_abbreviation': abbreviation,
            'material_count': sum(ids.values()),
        } for (description, abbreviation), ids in merged.items()]
        data.sort(key=lambda v: (v['item_value_description'].strip().upper() in PLACEHOLDER_VALUES,
                                 -v['material_count'], v['item_value_description']))
        return Response(data)


class UniversalSearch(APIView):
    permission_classes = [PagePermission]
    page_route = ['advanced-search']
    required_action = 'view'  # POST here is a search, not a create

    def post(self, request):
        table = request.data.get("table")

        if table == "manufacturer_reference":
            return dynamic_fuzzy_search_v3().post(request)

        elif table == "item_master":
            return DynamicItemFuzzySearch().post(request)

        return Response({"error": "Invalid table"}, status=400)


class DynamicItemAdvancedSearch(APIView):
    """
    Simple filter-based API for item_master advanced search.
    Uses existing dynamic filter object format:
    [
      { field: '289', operator: '=', value: '131378,175783' },
      { field: '32', operator: '=', value: '353487' }
    ]
    Does NOT use fuzzy search - simple exact/contains matching only.
    """
    permission_classes = [PagePermission]
    page_route = ['item-search']
    required_action = 'view'  # POST here is a search, not a create

    class StandardResultsSetPagination(PageNumberPagination):
        page_size = 50
        page_size_query_param = 'page_size'
        max_page_size = 200

    @staticmethod
    def get_lookup(field, operator):
        lookup_map = {
            '=': f"{field}__iexact",
            'equals': f"{field}__iexact",
            'contains': f"{field}__icontains",
            'startswith': f"{field}__istartswith",
            'endswith': f"{field}__iendswith",
            '>': f"{field}__gt",
            '<': f"{field}__lt",
        }
        return lookup_map.get(operator, f"{field}__icontains")

    def post(self, request):
        from core.project_rules import is_auto_project
        if is_auto_project(request):
            from library.project_search import advanced_item_search
            return advanced_item_search(self, request)
        filters = request.data.get("filters", [])

        if not isinstance(filters, list):
            return Response({"error": "Filters must be a list"}, status=400)

        # ----------------------------
        # 1️⃣ Get template_id from formData if provided
        # ----------------------------
        template_id = request.data.get("template_id")
        noun_id = request.data.get("noun")
        modifier1_id = request.data.get("modifier1")
        modifier2_id = request.data.get("modifier2")
        modifier3_id = request.data.get("modifier3")

        # ----------------------------
        # 2️⃣ Start with base queryset
        # data_mode: 'enriched' -> ItemMaster (only when the toggle asks for it),
        # anything else (incl. missing) -> existing source items: every ItemSource row with its
        # template's noun/modifiers; attribute values come from its ClassificationValue, if any
        # ----------------------------
        is_existing = request.data.get("data_mode") != "enriched"
        if is_existing:
            qs = existing_source_items_qs()
            # noun/modifier/template live on the classification template;
            # attribute values on the item's ClassificationValue record
            owner = 'classification_template__'
            template_field = 'classification_template_id'
            attr_prefix = 'material_code_classification__attributes__'
        else:
            owner = ''
            template_field = 'template_id'
            attr_prefix = 'attributes__'
            qs = ItemMaster.objects.select_related(
                'noun', 'modifier1', 'modifier2', 'modifier3',
                'uom', 'discipline', 'material_group', 'item_code'
            ).prefetch_related(
                'attributes', 'ItemMaster_references'
            ).filter(Q(classification__isCompleted=True) |
                     Q(classification__isnull=True, isCompleted=True))

        # Apply noun/modifier filters
        if noun_id:
            qs = qs.filter(**{f'{owner}noun_id': noun_id})
        if modifier1_id:
            qs = qs.filter(**{f'{owner}modifier1_id': modifier1_id})
        if modifier2_id:
            qs = qs.filter(**{f'{owner}modifier2_id': modifier2_id})
        if modifier3_id:
            qs = qs.filter(**{f'{owner}modifier3_id': modifier3_id})
        if template_id:
            qs = qs.filter(**{template_field: template_id})

        # ----------------------------
        # 3️⃣ Apply dynamic filters
        # ----------------------------
        # Group filters by attribute_id - each attribute filter should match on DIFFERENT attribute rows
        attribute_filters = {}  # { attribute_id: [values] }

        for f in filters:
            field = f.get("field")
            operator = f.get("operator", "=")
            value = f.get("value")

            if not field or value is None:
                continue

            # Parse values (comma-separated for multiple)
            if ',' in str(value):
                values_list = [v.strip() for v in str(value).split(',') if v.strip()]
            else:
                values_list = [str(value).strip()] if str(value).strip() else []

            if not values_list:
                continue

            # Group by attribute_id
            if field not in attribute_filters:
                attribute_filters[field] = []
            attribute_filters[field].append({'operator': operator, 'values': values_list, 'match': f.get('match')})

        # Apply filters - each attribute filter needs to match on DIFFERENT rows
        for attr_id, conditions in attribute_filters.items():
            # For this attribute, we need to find ItemMaster where ANY of the conditions match
            # Build a subquery for this attribute
            attr_q = Q()

            for cond in conditions:
                operator = cond['operator']
                values = cond['values']

                a = attr_prefix
                if operator == '=' and cond.get('match') == 'text':
                    # Typed value(s): match the value's abbreviation or description (case-insensitive)
                    for v in values:
                        attr_q |= Q(**{f'{a}attribute_id': int(attr_id), f'{a}value__item_value_abbreviation__iexact': v}) \
                               | Q(**{f'{a}attribute_id': int(attr_id), f'{a}value__item_value_description__iexact': v})
                elif operator == '=':
                    # Match any of the values for this attribute
                    attr_q |= Q(**{f'{a}attribute_id': int(attr_id), f'{a}value_id__in': values})
                else:
                    # For other operators, check value field
                    for v in values:
                        lookup = self.get_lookup(f"{a}value", operator)
                        attr_q |= Q(**{f'{a}attribute_id': int(attr_id)}) & Q(**{lookup: v})

            # Each attribute filter must match (AND between different attributes)
            qs = qs.filter(attr_q)

        qs = qs.distinct()

        # ----------------------------
        # 4️⃣ Pagination
        # ----------------------------
        paginator = self.StandardResultsSetPagination()
        page = paginator.paginate_queryset(qs, request, view=self)

        if is_existing:
            serializer = ExistingSourceItemSearchSerializer(page, many=True)
        else:
            serializer = ItemMasterSerializer(page, many=True)

        return paginator.get_paginated_response(serializer.data)

class ItemAdvancedSearchExcelExport(SearchExcelExportMixin, DynamicItemAdvancedSearch):
    """Excel export of the Item Master Advanced Search (item-search page), columns as shown in the UI."""
    permission_classes = [PagePermission]
    page_route = ['item-search']
    required_action = 'export'
    export_sheet_title = 'Item Master'
    export_filename = 'Item_Master_Advanced_Search.xlsx'
    export_columns = [
        ('Item Code', 'item_code'),
        ('Short Description', 'short_desc'),
        ('Company Code', 'company_code'),
        ('UOM', 'uom_description'),
        ('Material Group', 'material_group_description'),
        ('PO Text', 'po_text'),
    ]


class ReportView(APIView):
    """Report screen: Discipline-wise incomplete mandatory fields + paginated item details."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'view'

    def get(self, request):
        from .report import build_incomplete_report, get_report, report_rows
        report, generated_at, can_refresh = get_report(build_incomplete_report, request.user, request.GET.get('refresh') == '1')
        try:
            page = max(int(request.GET.get('page', 1)), 1)
            size = min(max(int(request.GET.get('page_size', 10)), 1), 100)
        except ValueError:
            page, size = 1, 10
        chunk = report['items'][(page - 1) * size: page * size]
        return Response({
            'summary': report['summary'],
            'total': report['total'],
            'count': len(report['items']),
            'results': report_rows(chunk, report['mandatory'], report['placeholders']),
            'generated_at': generated_at,
            'can_refresh': can_refresh,
        })


class ReportExcelExport(APIView):
    """Excel of the Report screen: Summary sheet + Details sheet (one row per Item Source Value)."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'export'

    def get(self, request):
        import tempfile
        import xlsxwriter  # constant_memory mode: fast and low-memory for ~500k+ rows
        from .report import build_incomplete_report, get_report, report_rows
        report = get_report(build_incomplete_report, request.user)[0]   # what this user's screen shows

        fd, path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        try:
            # strings stay text: no URL/number auto-conversion (material codes, data URLs)
            wb = xlsxwriter.Workbook(path, {'constant_memory': True, 'strings_to_urls': False})
            bold = wb.add_format({'bold': True})

            ws = wb.add_worksheet('Summary')
            ws.write_row(0, 0, ['Discipline', 'Total Items', 'Complete Items',
                                'Items with incomplete mandatory fields', 'Mandatory Required',
                                'Mandatory Completed', 'Incomplete mandatory fields'], bold)
            for n, s in enumerate(report['summary'] + [report['total']], start=1):
                ws.write_row(n, 0, [s['discipline'], s['total_items'], s['complete_items'], s['items'],
                                    s['mandatory_required'], s['mandatory_completed'],
                                    s['incomplete_fields']])

            ws = wb.add_worksheet('Details')
            ws.write_row(0, 0, ['Material Code', 'Short Description', 'UOM Code', 'Discipline',
                                'Material Group', 'Template ID', 'Company Code', 'Data Basis',
                                'Mandatory Required', 'Mandatory Completed',
                                'Incomplete Mandatory Fields', 'Seq', 'Attribute', 'Value',
                                'Data Source', 'URL', 'Mandatory', 'Missing'], bold)
            row_no = 1
            items = report['items']
            for start in range(0, len(items), 2000):
                for r in report_rows(items[start:start + 2000], report['mandatory'], report['placeholders']):
                    head = [r['material_code'], r['short_desc'], r['uom_code'], r['discipline'],
                            r['material_group'], r['template_id'], r['company_code'], r['basis'],
                            r['mandatory_required'], r['mandatory_completed'], r['missing_count']]
                    for a in r['attributes'] or [{}]:
                        ws.write_row(row_no, 0, head + [
                            a.get('sequence_number'), a.get('attribute'), a.get('value'),
                            a.get('data_source'), a.get('url'),
                            'Yes' if a.get('mandatory') else 'No',
                            'Yes' if a.get('missing') else 'No'])
                        row_no += 1
            wb.close()

            with open(path, 'rb') as f:
                data = f.read()
        finally:
            os.remove(path)

        out = HttpResponse(data, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        out['Content-Disposition'] = 'attachment; filename="Mandatory_Field_Report.xlsx"'
        return out


class ClassCompletionView(APIView):
    """Report screen, Class Attribute Completion: all matrix attributes per classification."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'view'

    def get(self, request):
        from .report import build_class_completion, get_report, report_rows
        data, generated_at, can_refresh = get_report(build_class_completion, request.user, request.GET.get('refresh') == '1')
        try:
            page = max(int(request.GET.get('page', 1)), 1)
            size = min(max(int(request.GET.get('page_size', 10)), 1), 100)
        except ValueError:
            page, size = 1, 10
        chunk = data['items'][(page - 1) * size: page * size]
        return Response({
            'summary': data['summary'],
            'total': data['summary_total'],
            'count': len(data['items']),
            'results': report_rows(chunk, data['mandatory'], data['placeholders'], missing_scope='all'),
            'classifications': data['classifications'],
            'classifications_total': data['classifications_total'],
            'generated_at': generated_at,
            'can_refresh': can_refresh,
        })


class ClassCompletionExcelExport(APIView):
    """Excel of Class Attribute Completion: Classification sheet + Items sheet."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'export'

    def get(self, request):
        import tempfile
        import xlsxwriter
        from .report import build_class_completion, get_report, report_rows
        data = get_report(build_class_completion, request.user)[0]   # what this user's screen shows

        fd, path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        try:
            wb = xlsxwriter.Workbook(path, {'constant_memory': True, 'strings_to_urls': False})
            bold = wb.add_format({'bold': True})

            # Same structure as the Mandatory Field Completion Excel: Summary + Details
            ws = wb.add_worksheet('Summary')
            ws.write_row(0, 0, ['Discipline', 'Total Items', 'Complete Items',
                                'Items with incomplete attributes', 'Required', 'Completed',
                                'Incomplete attributes'], bold)
            for n, s in enumerate(data['summary'] + [data['summary_total']], start=1):
                ws.write_row(n, 0, [s['discipline'], s['total_items'], s['complete_items'], s['items'],
                                    s['required'], s['completed'], s['incomplete_fields']])

            ws = wb.add_worksheet('Details')
            ws.write_row(0, 0, ['Material Code', 'Short Description', 'UOM Code', 'Discipline',
                                'Material Group', 'Template ID', 'Company Code', 'Data Basis',
                                'Required', 'Completed', 'Incomplete', 'Seq', 'Attribute', 'Value',
                                'Data Source', 'URL', 'Mandatory', 'Missing'], bold)
            row_no = 1
            items = data['items']
            for start in range(0, len(items), 2000):
                for r in report_rows(items[start:start + 2000], data['mandatory'], data['placeholders'],
                                     missing_scope='all'):
                    head = [r['material_code'], r['short_desc'], r['uom_code'], r['discipline'],
                            r['material_group'], r['template_id'], r['company_code'], r['basis'],
                            r['required'], r['completed'], r['incomplete']]
                    for a in r['attributes'] or [{}]:
                        ws.write_row(row_no, 0, head + [
                            a.get('sequence_number'), a.get('attribute'), a.get('value'),
                            a.get('data_source'), a.get('url'),
                            'Yes' if a.get('mandatory') else 'No',
                            'Yes' if a.get('missing') else 'No'])
                        row_no += 1

            ws = wb.add_worksheet('Classification')
            ws.write_row(0, 0, ['Template ID', 'Noun', 'Modifier 1', 'Modifier 2', 'Modifier 3',
                                'Attributes in Matrix', 'Mandatory Attributes', 'Items',
                                'Total Required', 'Filled', 'Remaining', 'Completion %',
                                'Fully Completed Items'], bold)
            for n, c in enumerate(data['classifications'] + [data['classifications_total']], start=1):
                ws.write_row(n, 0, [c['template_id'], c.get('noun'), c.get('modifier1'), c.get('modifier2'),
                                    c.get('modifier3'), c.get('attributes'), c.get('mandatory_attributes'),
                                    c['items'], c['required'], c['filled'], c['remaining'],
                                    c['completion_pct'], c['complete_items']])
            wb.close()
            with open(path, 'rb') as f:
                content = f.read()
        finally:
            os.remove(path)

        out = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        out['Content-Disposition'] = 'attachment; filename="Class_Attribute_Completion.xlsx"'
        return out


class PlaceholderReportView(APIView):
    """Report screen, Placeholder Detection: placeholder values in attribute fields (paginated)."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'view'

    def get(self, request):
        from .report import build_placeholder_report, get_report, report_rows
        data, generated_at, can_refresh = get_report(build_placeholder_report, request.user, request.GET.get('refresh') == '1')
        try:
            page = max(int(request.GET.get('page', 1)), 1)
            size = min(max(int(request.GET.get('page_size', 10)), 1), 100)
        except ValueError:
            page, size = 1, 10
        chunk = data['items'][(page - 1) * size: page * size]
        return Response({
            'summary': data['summary'],
            'total': data['summary_total'],
            'count': len(data['items']),
            'results': report_rows(chunk, data['mandatory'], data['placeholders'], missing_scope='placeholder'),
            'generated_at': generated_at,
            'can_refresh': can_refresh,
        })


class PlaceholderReportExcelExport(APIView):
    """Excel of Placeholder Detection: Summary + Details (same structure as the other report exports)."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'export'

    def get(self, request):
        import tempfile
        import xlsxwriter
        from .report import build_placeholder_report, get_report, report_rows
        data = get_report(build_placeholder_report, request.user)[0]   # what this user's screen shows

        fd, path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        try:
            wb = xlsxwriter.Workbook(path, {'constant_memory': True, 'strings_to_urls': False})
            bold = wb.add_format({'bold': True})

            ws = wb.add_worksheet('Summary')
            ws.write_row(0, 0, ['Discipline', 'Total Items', 'Clean Items', 'Items with placeholders',
                                'Values Checked', 'Valid Values', 'Placeholder Values',
                                'Mandatory Placeholders'], bold)
            for n, s in enumerate(data['summary'] + [data['summary_total']], start=1):
                ws.write_row(n, 0, [s['discipline'], s['total_items'], s['clean_items'], s['items'],
                                    s['checked'], s['valid'], s['placeholders'], s['mandatory_placeholders']])

            ws = wb.add_worksheet('Details')
            ws.write_row(0, 0, ['Material Code', 'Short Description', 'UOM Code', 'Discipline',
                                'Material Group', 'Template ID', 'Company Code', 'Data Basis',
                                'Values Checked', 'Valid', 'Placeholders', 'Seq', 'Attribute', 'Value',
                                'Data Source', 'URL', 'Mandatory', 'Placeholder'], bold)
            row_no = 1
            items = data['items']
            for start in range(0, len(items), 2000):
                for r in report_rows(items[start:start + 2000], data['mandatory'], data['placeholders'],
                                     missing_scope='placeholder'):
                    head = [r['material_code'], r['short_desc'], r['uom_code'], r['discipline'],
                            r['material_group'], r['template_id'], r['company_code'], r['basis'],
                            r['checked'], r['valid'], r['placeholders']]
                    for a in r['attributes'] or [{}]:
                        ws.write_row(row_no, 0, head + [
                            a.get('sequence_number'), a.get('attribute'), a.get('value'),
                            a.get('data_source'), a.get('url'),
                            'Yes' if a.get('mandatory') else 'No',
                            'Yes' if a.get('placeholder') else 'No'])
                        row_no += 1
            wb.close()
            with open(path, 'rb') as f:
                content = f.read()
        finally:
            os.remove(path)

        out = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        out['Content-Disposition'] = 'attachment; filename="Placeholder_Detection.xlsx"'
        return out


class SourceGapReportView(APIView):
    """Report screen, Source Gap Report: enriched records whose values have no source reference."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'view'

    def get(self, request):
        from .report import build_source_gap_report, get_report, report_rows
        data, generated_at, can_refresh = get_report(build_source_gap_report, request.user, request.GET.get('refresh') == '1')
        try:
            page = max(int(request.GET.get('page', 1)), 1)
            size = min(max(int(request.GET.get('page_size', 10)), 1), 100)
        except ValueError:
            page, size = 1, 10
        chunk = data['items'][(page - 1) * size: page * size]
        return Response({
            'summary': data['summary'],
            'total': data['summary_total'],
            'count': len(data['items']),
            'results': report_rows(chunk, data['mandatory'], data['placeholders'], missing_scope='source'),
            'generated_at': generated_at,
            'can_refresh': can_refresh,
        })


class SourceGapReportExcelExport(APIView):
    """Excel of the Source Gap Report: Summary + Details (same structure as the other report exports)."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'export'

    def get(self, request):
        import tempfile
        import xlsxwriter
        from .report import build_source_gap_report, get_report, report_rows
        data = get_report(build_source_gap_report, request.user)[0]   # what this user's screen shows

        fd, path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        try:
            wb = xlsxwriter.Workbook(path, {'constant_memory': True, 'strings_to_urls': False})
            bold = wb.add_format({'bold': True})

            ws = wb.add_worksheet('Summary')
            ws.write_row(0, 0, ['Discipline', 'Enriched Items', 'Items with source', 'Items with source gap',
                                'Attribute Values', 'With Source', 'Without Source'], bold)
            for n, s in enumerate(data['summary'] + [data['summary_total']], start=1):
                ws.write_row(n, 0, [s['discipline'], s['total_items'], s['sourced_items'], s['items'],
                                    s['values'], s['with_source'], s['without_source']])

            ws = wb.add_worksheet('Details')
            ws.write_row(0, 0, ['Material Code', 'Short Description', 'UOM Code', 'Discipline',
                                'Material Group', 'Template ID', 'Company Code', 'Data Basis',
                                'Attribute Values', 'With Source', 'Without Source', 'Seq', 'Attribute',
                                'Value', 'Data Source', 'URL', 'Mandatory', 'No Source'], bold)
            row_no = 1
            for r in report_rows(data['items'], data['mandatory'], data['placeholders'], missing_scope='source'):
                head = [r['material_code'], r['short_desc'], r['uom_code'], r['discipline'],
                        r['material_group'], r['template_id'], r['company_code'], r['basis'],
                        r['values'], r['with_source'], r['without_source']]
                for a in r['attributes'] or [{}]:
                    ws.write_row(row_no, 0, head + [
                        a.get('sequence_number'), a.get('attribute'), a.get('value'),
                        a.get('data_source'), a.get('url'),
                        'Yes' if a.get('mandatory') else 'No',
                        'Yes' if a.get('missing') else 'No'])
                    row_no += 1
            wb.close()
            with open(path, 'rb') as f:
                content = f.read()
        finally:
            os.remove(path)

        out = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        out['Content-Disposition'] = 'attachment; filename="Source_Gap_Report.xlsx"'
        return out


class ExactDuplicateReportView(APIView):
    """Report screen, Exact Duplicate: material codes sharing the same Manufacturer + Part Number."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'view'

    def get(self, request):
        from .report import build_exact_duplicate_report, get_report, report_rows
        data, generated_at, can_refresh = get_report(build_exact_duplicate_report, request.user, request.GET.get('refresh') == '1')
        try:
            page = max(int(request.GET.get('page', 1)), 1)
            size = min(max(int(request.GET.get('page_size', 10)), 1), 100)
        except ValueError:
            page, size = 1, 10
        chunk = data['items'][(page - 1) * size: page * size]
        return Response({
            'summary': data['summary'],
            'total': data['summary_total'],
            'count': len(data['items']),
            'results': report_rows(chunk, data['mandatory'], data['placeholders'], missing_scope='duplicate'),
            'generated_at': generated_at,
            'can_refresh': can_refresh,
        })


class ExactDuplicateReportExcelExport(APIView):
    """Excel of the Exact Duplicate report: Summary + Details (same structure as the other report exports)."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'export'

    def get(self, request):
        import tempfile
        import xlsxwriter
        from .report import build_exact_duplicate_report, get_report, report_rows
        data = get_report(build_exact_duplicate_report, request.user)[0]   # what this user's screen shows

        fd, path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        try:
            wb = xlsxwriter.Workbook(path, {'constant_memory': True, 'strings_to_urls': False})
            bold = wb.add_format({'bold': True})

            ws = wb.add_worksheet('Summary')
            ws.write_row(0, 0, ['Discipline', 'Total Items', 'Unique Items', 'Items in Duplicate',
                                'Items in Duplicate Groups', 'Redundant Items'], bold)
            for n, s in enumerate(data['summary'] + [data['summary_total']], start=1):
                ws.write_row(n, 0, [s['discipline'], s['total_items'], s['unique_items'], s['items'],
                                    s['groups'], s['redundant_items']])

            ws = wb.add_worksheet('Details')
            ws.write_row(0, 0, ['Duplicate Group', 'Group Size', 'Material Code', 'Short Description',
                                'UOM Code', 'Discipline', 'Material Group', 'Template ID', 'Company Code',
                                'Data Basis', 'Manufacturer', 'Part Number', 'Attribute Values',
                                'Seq', 'Attribute', 'Value', 'Data Source', 'URL', 'Mandatory'], bold)
            row_no = 1
            items = data['items']
            for start in range(0, len(items), 2000):
                for r in report_rows(items[start:start + 2000], data['mandatory'], data['placeholders'],
                                     missing_scope='duplicate'):
                    head = [r['group_id'], r['group_size'], r['material_code'], r['short_desc'], r['uom_code'],
                            r['discipline'], r['material_group'], r['template_id'], r['company_code'],
                            r['basis'], r['manufacturer'], r['part_number'], r['attribute_values']]
                    for a in r['attributes'] or [{}]:
                        ws.write_row(row_no, 0, head + [
                            a.get('sequence_number'), a.get('attribute'), a.get('value'),
                            a.get('data_source'), a.get('url'),
                            ('Yes' if a.get('mandatory') else 'No') if a else None])
                        row_no += 1
            wb.close()
            with open(path, 'rb') as f:
                content = f.read()
        finally:
            os.remove(path)

        out = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        out['Content-Disposition'] = 'attachment; filename="Exact_Duplicate_Report.xlsx"'
        return out


class AttributeDuplicateReportView(APIView):
    """Report screen, Attribute Duplicate: material codes with exactly the same attribute values."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'view'

    def get(self, request):
        from .report import build_attribute_duplicate_report, get_report, report_rows
        data, generated_at, can_refresh = get_report(build_attribute_duplicate_report, request.user, request.GET.get('refresh') == '1')
        try:
            page = max(int(request.GET.get('page', 1)), 1)
            size = min(max(int(request.GET.get('page_size', 10)), 1), 100)
        except ValueError:
            page, size = 1, 10
        chunk = data['items'][(page - 1) * size: page * size]
        return Response({
            'summary': data['summary'],
            'total': data['summary_total'],
            'count': len(data['items']),
            'results': report_rows(chunk, data['mandatory'], data['placeholders'], missing_scope='duplicate'),
            'generated_at': generated_at,
            'can_refresh': can_refresh,
        })


class AttributeDuplicateReportExcelExport(APIView):
    """
    Excel of the Attribute Duplicate report: Summary + Details. Details has one row per material code
    (its matched attribute values in one cell): one row per attribute could exceed Excel's row limit.
    """
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'export'

    def get(self, request):
        import tempfile
        import xlsxwriter
        from .report import build_attribute_duplicate_report, get_report, item_details
        data = get_report(build_attribute_duplicate_report, request.user)[0]   # what this user's screen shows

        fd, path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        try:
            wb = xlsxwriter.Workbook(path, {'constant_memory': True, 'strings_to_urls': False,
                                            'strings_to_formulas': False})
            bold = wb.add_format({'bold': True})

            ws = wb.add_worksheet('Summary')
            ws.write_row(0, 0, ['Discipline', 'Total Items', 'Unique Items', 'Items in Duplicate',
                                'Items in Duplicate Groups', 'Redundant Items'], bold)
            for n, s in enumerate(data['summary'] + [data['summary_total']], start=1):
                ws.write_row(n, 0, [s['discipline'], s['total_items'], s['unique_items'], s['items'],
                                    s['groups'], s['redundant_items']])

            ws = wb.add_worksheet('Details')
            ws.write_row(0, 0, ['Duplicate Group', 'Group Size', 'Material Code', 'Short Description',
                                'UOM Code', 'Discipline', 'Material Group', 'Template ID', 'Company Code',
                                'Data Basis', 'Matched Values', 'Attribute Values'], bold)
            row_no = 1
            items = data['items']
            for start in range(0, len(items), 2000):
                chunk = items[start:start + 2000]
                details = item_details([i['material_code'] for i in chunk])
                for i in chunk:
                    d = details.get(i['material_code'], {})
                    ws.write_row(row_no, 0, [
                        i['group_id'], i['group_size'], i['material_code'], d.get('short_desc') or '',
                        d.get('uom_code') or '', d.get('discipline_name') or '',
                        d.get('material_group_desc') or '', i['template_id'], d.get('company_code') or '',
                        i['basis'], i['attribute_values'], i['attribute_text']])
                    row_no += 1
            wb.close()
            with open(path, 'rb') as f:
                content = f.read()
        finally:
            os.remove(path)

        out = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        out['Content-Disposition'] = 'attachment; filename="Attribute_Duplicate_Report.xlsx"'
        return out


class ValueAdditionReportView(APIView):
    """
    Report screen, Value Edition: attributes / materials users enriched vs the client's original data.
    ?section=materials (default) | attributes, &discipline= filters the rows (summary lists all disciplines).
    """
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'view'

    def get(self, request):
        from .report import build_value_addition_report, get_report, value_addition_rows
        data, generated_at, can_refresh = get_report(build_value_addition_report, request.user, request.GET.get('refresh') == '1')
        try:
            page = max(int(request.GET.get('page', 1)), 1)
            size = min(max(int(request.GET.get('page_size', 10)), 1), 100)
        except ValueError:
            page, size = 1, 10
        materials, records = value_addition_rows(data, request.GET.get('discipline'))
        rows = records if request.GET.get('section') == 'attributes' else materials
        return Response({
            'summary': data['summary'],
            'total': data['summary_total'],
            'count': len(rows),
            'results': rows[(page - 1) * size: page * size],
            'generated_at': generated_at,
            'can_refresh': can_refresh,
        })


class ValueAdditionReportExcelExport(APIView):
    """Excel of the Value Edition report (?discipline= filters it): Summary + Material-wise + Attribute-wise."""
    permission_classes = [PagePermission]
    page_route = ['report']
    required_action = 'export'

    def get(self, request):
        import tempfile
        import xlsxwriter
        from django.utils import timezone as dj_timezone
        from .report import build_value_addition_report, get_report, value_addition_rows
        discipline = request.GET.get('discipline')
        data = get_report(build_value_addition_report, request.user)[0]   # what this user's screen shows
        materials, records = value_addition_rows(data, discipline)
        if discipline is None:
            summary = data['summary'] + [data['summary_total']]
        else:
            summary = [s for s in data['summary'] if s['discipline'] == discipline]

        def when(value):
            if dj_timezone.is_aware(value):
                value = dj_timezone.localtime(value)
            return value.strftime('%d-%b-%Y %H:%M')

        fd, path = tempfile.mkstemp(suffix='.xlsx')
        os.close(fd)
        try:
            wb = xlsxwriter.Workbook(path, {'constant_memory': True, 'strings_to_urls': False,
                                            'strings_to_formulas': False})
            bold = wb.add_format({'bold': True})

            ws = wb.add_worksheet('Summary')
            ws.write_row(0, 0, ['Discipline', 'Total Items', 'Materials Enriched', 'Attributes Enriched',
                                'New Attributes', 'Corrected Existing Values'], bold)
            for n, s in enumerate(summary, start=1):
                ws.write_row(n, 0, [s['discipline'], s['total_items'], s['materials_enriched'],
                                    s['attributes_enriched'], s['new_attributes'], s['corrected_attributes']])

            ws = wb.add_worksheet('Material-wise Details')
            ws.write_row(0, 0, ['Material Code', 'Short Description', 'Discipline', 'Manufacturer', 'Part Number',
                                'Attribute Name', 'Original Value', 'Enriched Value', 'Enrichment Type',
                                'Enriched By', 'Enrichment Date'], bold)
            row_no = 1
            for m in materials:
                for a in m['attributes']:
                    ws.write_row(row_no, 0, [
                        m['material_code'], m['short_desc'], m['discipline'], m['manufacturer'], m['part_number'],
                        a['attribute'], a['original_value'], a['enriched_value'], a['enrichment_type'],
                        m['enriched_by'], when(m['enriched_date'])])
                    row_no += 1

            ws = wb.add_worksheet('Attribute-wise Details')
            ws.write_row(0, 0, ['Attribute Name', 'Material Code', 'Discipline', 'Original Value', 'Enriched Value',
                                'Enrichment Type', 'Enriched By', 'Enrichment Date'], bold)
            for n, r in enumerate(records, start=1):
                ws.write_row(n, 0, [
                    r['attribute'], r['material_code'], r['discipline'], r['original_value'], r['enriched_value'],
                    r['enrichment_type'], r['enriched_by'], when(r['enriched_date'])])
            wb.close()
            with open(path, 'rb') as f:
                content = f.read()
        finally:
            os.remove(path)

        out = HttpResponse(content, content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        out['Content-Disposition'] = 'attachment; filename="Value_Edition_Report.xlsx"'
        return out


# ---------------------------------------------------------------------------
# Manufacturer Part Number verification (Gemini + source evidence), Material Enrichment Update
# ---------------------------------------------------------------------------

class MpnVerifyAPIView(APIView):
    """
    POST {manufacturer_id, mpn, item_code, template_id, force?}
    Verifies one manufacturer part number and maps verified values to the template's mandatory
    attributes. Saves nothing on the item: the page fills empty attributes and the user saves as usual.
    """
    permission_classes = [PagePermission]
    page_route = ['item-master-2', 'item-master']
    required_action = 'view'   # reads/caches verification results; item data is saved via im-dropdown PUT

    def post(self, request):
        from library.services import mpn_verifier

        if not mpn_verifier.is_enabled():
            return Response({'enabled': False, 'status': 'DISABLED',
                             'message': 'Part number verification is not available: install the headless browser '
                                        '(pip install playwright && python -m playwright install chromium).'})

        manufacturer_id = request.data.get('manufacturer_id')
        mpn = str(request.data.get('mpn') or '').strip()
        item_code = request.data.get('item_code')
        template_id = request.data.get('template_id')
        force = bool(request.data.get('force'))

        if not manufacturer_id or not mpn:
            return Response({'error': 'manufacturer_id and mpn are required'}, status=status.HTTP_400_BAD_REQUEST)
        if not ManufacturerDetails.objects.filter(pk=manufacturer_id).exists():
            return Response({'error': 'Manufacturer not found'}, status=status.HTTP_404_NOT_FOUND)

        try:
            data = mpn_verifier.verify_for_item(manufacturer_id, mpn[:40], item_code, template_id,
                                                force=force, user_id=request.user.id)
        except Exception:  # noqa: BLE001 - never break the page; report as unverified
            logger.exception('MPN verification failed for %s / %s', manufacturer_id, mpn)
            return Response({'enabled': True, 'status': 'UNVERIFIED', 'mpn': mpn,
                             'message': 'Verification failed on the server. Try Re-verify later.'})
        return Response(data)


class MpnGoogleCheckAPIView(APIView):
    """
    POST {manufacturer_id, mpn, item_code, template_id}
    Material Enrichment Update: Google Search (Gemini) for "<mpn> specification". Verifies the part number and its
    manufacturer and returns its specifications (library/services/mpn_google_check.py). Saves nothing on the item.
    """
    permission_classes = [PagePermission]
    page_route = 'item-master-2'
    required_action = 'view'

    def post(self, request):
        from library.services import mpn_google_check
        from library.services.mpn_verifier import normalize_mpn

        manufacturer_id, template_id = request.data.get('manufacturer_id'), request.data.get('template_id')
        mpn = str(request.data.get('mpn') or '').strip()
        if not str(manufacturer_id or '').isdigit() or not str(template_id or '').isdigit() \
                or not normalize_mpn(mpn) or len(mpn) > 40:
            return Response({'error': 'manufacturer_id, template_id and mpn (up to 40 characters) are required'},
                            status=status.HTTP_400_BAD_REQUEST)
        try:
            return Response(mpn_google_check.check(
                manufacturer_id, mpn, request.data.get('item_code'), template_id, user_id=request.user.id))
        except (ManufacturerDetails.DoesNotExist, ClassificationMaster.DoesNotExist):
            return Response({'error': 'Manufacturer or class not found'}, status=status.HTTP_404_NOT_FOUND)
        except Exception:  # noqa: BLE001 - never break the page
            logger.exception('Google part number check failed for %s / %s', manufacturer_id, mpn)
            return Response({'error': 'The search failed on the server. Try again later.'},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)


class AttributeVerifyAPIView(APIView):
    """
    POST {rows: [{key, attribute_name, value, abbreviation, url}], manufacturers: [{manufacturer_id, mpn}]}
    Material Enrichment Update, Attributes "Verify" column: is each value really on its source page
    (the row's URL, else the item's verified manufacturer part number sources)? Saves nothing.
    See library/services/attribute_verifier.py.
    """
    permission_classes = [PagePermission]
    page_route = ['item-master-2', 'item-master']
    required_action = 'view'

    def post(self, request):
        from library.services import attribute_verifier

        rows = request.data.get('rows')
        manufacturers = request.data.get('manufacturers') or []
        if not isinstance(rows, list) or not isinstance(manufacturers, list):
            return Response({'error': 'rows and manufacturers must be lists'}, status=status.HTTP_400_BAD_REQUEST)
        try:
            results = attribute_verifier.verify_rows(rows, manufacturers)
        except Exception:  # noqa: BLE001 - never break the page
            logger.exception('Attribute verification failed')
            return Response({'error': 'Verification failed on the server.'}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
        return Response({'results': results})


class MpnVerifyHistoryAPIView(APIView):
    """GET ?manufacturer_id=&mpn= : last verification runs for one manufacturer part number."""
    permission_classes = [PagePermission]
    page_route = ['item-master-2', 'item-master']
    required_action = 'view'

    def get(self, request):
        from library.models import MpnVerificationHistory
        from library.services.mpn_verifier import normalize_mpn

        manufacturer_id = request.GET.get('manufacturer_id')
        mpn = request.GET.get('mpn')
        if not manufacturer_id or not mpn:
            return Response({'error': 'manufacturer_id and mpn are required'}, status=status.HTTP_400_BAD_REQUEST)

        rows = MpnVerificationHistory.objects.filter(
            verification__manufacturer_id=manufacturer_id,
            verification__normalized_mpn=normalize_mpn(mpn),
        ).exclude(triggered_by='google').order_by('-created_date')[:20]     # verification runs only
        users = dict(User.objects.filter(id__in={r.created_by for r in rows if r.created_by})
                     .values_list('id', 'username'))
        return Response([{
            'status': r.status,
            'triggered_by': r.triggered_by,
            'created_date': r.created_date,
            'created_by_username': users.get(r.created_by),
            'error': r.error,
            'sources_checked': [
                {k: s.get(k) for k in ('url', 'source_type', 'http_status', 'mpn_found', 'manufacturer_found', 'passed', 'error')}
                for s in (r.sources_checked or [])
            ],
        } for r in rows])


class MpnConfirmAPIView(APIView):
    """
    POST {manufacturer_id, mpn, url, manual?}: the user found the part on a page (e.g. with
    "Search on Google" in their own browser). The server opens the link and confirms the part
    number and manufacturer on it; manual=True saves a traceable manual confirmation instead.
    """
    permission_classes = [PagePermission]
    page_route = ['item-master-2', 'item-master']
    required_action = 'view'

    def post(self, request):
        from library.services import mpn_verifier

        manufacturer_id = request.data.get('manufacturer_id')
        mpn = str(request.data.get('mpn') or '').strip()[:40]
        url = str(request.data.get('url') or '').strip()[:2000]
        if not manufacturer_id or not mpn or not url:
            return Response({'ok': False, 'message': 'manufacturer_id, mpn and url are required'},
                            status=status.HTTP_400_BAD_REQUEST)
        if not ManufacturerDetails.objects.filter(pk=manufacturer_id).exists():
            return Response({'ok': False, 'message': 'Manufacturer not found'}, status=status.HTTP_404_NOT_FOUND)
        try:
            data, error = mpn_verifier.confirm_by_user(
                manufacturer_id, mpn, url, user_id=request.user.id,
                username=getattr(request.user, 'username', ''), manual=bool(request.data.get('manual')))
        except Exception:  # noqa: BLE001
            logger.exception('MPN confirmation failed for %s / %s', manufacturer_id, mpn)
            return Response({'ok': False, 'message': 'Confirmation failed on the server. Try again.'})
        return Response(error or data)


# ---------- Material Enrichment Update (item-master-2): Attachment tab (files of an enriched item) ----------

ATTACHMENT_MAX_BYTES = 25 * 1024 * 1024          # 25 MB per file
ATTACHMENT_MAX_PER_ITEM = 50
ATTACHMENT_EXTENSIONS = {
    # PDF / Word
    '.pdf', '.doc', '.docx',
    # Excel
    '.xls', '.xlsx', '.xlsm', '.csv',
    # images
    '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.tif', '.tiff',
}


class ItemMasterAttachmentAPIView(APIView):
    """
    Files attached to a material (Material Code), shown in the Material Enrichment Update Attachment tab.
    Linked to the Material Code, so files can be added before (or without) saving the enriched item.

    GET    item-master-attachments/?item_code=<code>     list (or ?item_master=<id>: its material's files)
    POST   item-master-attachments/                      multipart: item_code (or item_master), file;
                                                         item_master is optional and also stored when given
    GET    item-master-attachments/<pk>/download/        the file (always as a download)
    DELETE item-master-attachments/<pk>/                 remove the row and its stored file

    Viewing needs View on the Material Enrichment screens; uploading or deleting needs Edit.
    Nothing else on the item is changed.
    """
    permission_classes = [PagePermission]
    page_route = ['item-master-2', 'item-master']
    parser_classes = [MultiPartParser, FormParser, JSONParser]

    def get_required_action(self, request):
        return 'view' if request.method in ('GET', 'HEAD', 'OPTIONS') else 'edit'

    def get(self, request, pk=None, download=False):
        if pk is not None:
            if not download:
                return Response(status=status.HTTP_405_METHOD_NOT_ALLOWED)
            return self._download(pk)
        item_code = str(request.GET.get('item_code') or '').strip()
        item_master_id = request.GET.get('item_master')
        if not item_code and str(item_master_id or '').isdigit():
            item_master = ItemMaster.objects.filter(pk=int(item_master_id)).first()
            item_code = item_master.item_code_id if item_master else ''
            if not item_master:
                return Response([])
        if not item_code:
            return Response({'error': 'item_code is required'}, status=status.HTTP_400_BAD_REQUEST)
        rows = ItemMasterAttachments.objects.filter(item_code_id=item_code).order_by('created_date')
        return Response(ItemMasterAttachmentSerializer(rows, many=True).data)

    def post(self, request, pk=None, download=False):
        if pk is not None or download:
            return Response(status=status.HTTP_405_METHOD_NOT_ALLOWED)
        item_code = str(request.data.get('item_code') or '').strip()
        item_master_id = request.data.get('item_master')
        upload = request.FILES.get('file')

        # optional: the saved enriched item, also linked when given
        item_master = None
        if str(item_master_id or '').isdigit() and int(item_master_id) > 0:
            item_master = ItemMaster.objects.filter(pk=int(item_master_id)).first()
            if not item_master:
                return Response({'error': 'Enriched item not found.'}, status=status.HTTP_400_BAD_REQUEST)
            if item_code and item_code != item_master.item_code_id:
                return Response({'error': 'The enriched item belongs to another material.'},
                                status=status.HTTP_400_BAD_REQUEST)
            item_code = item_master.item_code_id
        if not item_code:
            return Response({'error': 'Select a material first, then add attachments.'}, status=status.HTTP_400_BAD_REQUEST)
        if not ItemSource.objects.filter(material_code=item_code).exists():
            return Response({'error': 'Material not found.'}, status=status.HTTP_400_BAD_REQUEST)
        if not upload:
            return Response({'error': 'No file received.'}, status=status.HTTP_400_BAD_REQUEST)

        # keep only the base name, whichever path separator the browser sent
        file_name = (upload.name or '').replace('\\', '/').rsplit('/', 1)[-1].strip()[:255]
        ext = os.path.splitext(file_name)[1].lower()
        if not file_name or ext not in ATTACHMENT_EXTENSIONS:
            return Response({'error': 'File type not allowed. Use PDF, Word, Excel/CSV or an image.'},
                            status=status.HTTP_400_BAD_REQUEST)
        if upload.size == 0:
            return Response({'error': 'The file is empty.'}, status=status.HTTP_400_BAD_REQUEST)
        if upload.size > ATTACHMENT_MAX_BYTES:
            return Response({'error': 'File is larger than 25 MB.'}, status=status.HTTP_400_BAD_REQUEST)
        if ItemMasterAttachments.objects.filter(item_code_id=item_code).count() >= ATTACHMENT_MAX_PER_ITEM:
            return Response({'error': f'An item can have at most {ATTACHMENT_MAX_PER_ITEM} attachments.'},
                            status=status.HTTP_400_BAD_REQUEST)

        row = ItemMasterAttachments.objects.create(
            item_code_id=item_code, ItemMaster=item_master, file=upload, file_name=file_name,
            file_type=ext.lstrip('.'), file_size=upload.size,
            created_by=request.user.id, modified_by=request.user.id,
        )
        return Response(ItemMasterAttachmentSerializer(row).data, status=status.HTTP_201_CREATED)

    def delete(self, request, pk=None, download=False):
        if pk is None or download:
            return Response(status=status.HTTP_405_METHOD_NOT_ALLOWED)
        row = get_object_or_404(ItemMasterAttachments, pk=pk)
        row.delete()   # the stored file is removed by the post_delete handler in models.py
        return Response(status=status.HTTP_204_NO_CONTENT)

    @staticmethod
    def _download(pk):
        row = get_object_or_404(ItemMasterAttachments, pk=pk)
        if not row.file or not row.file.storage.exists(row.file.name):
            raise Http404('File not found')
        content_type = mimetypes.guess_type(row.file_name)[0] or 'application/octet-stream'
        response = FileResponse(row.file.open('rb'), as_attachment=True,
                                filename=row.file_name or os.path.basename(row.file.name),
                                content_type=content_type)
        response['X-Content-Type-Options'] = 'nosniff'
        return response


# ---------- Material Enrichment Update (item-master-2): Class dropdown ----------

class ClassDropdownAPIView(APIView):
    """
    GET class-dropdown/ : the Classes (Noun + Modifier 1-3 combinations, library/services/class_master.py),
    with the Noun / Modifier ids to fill in on the page. The Class table is synced from Classification
    Master first, so new templates (also Excel uploads) and renamed Nouns / Modifiers show at once.
    """
    permission_classes = [PagePermission]
    page_route = ['item-master-2', 'item-master']
    required_action = 'view'

    def get(self, request):
        from library.services.class_master import sync_classes
        try:
            sync_classes()
        except Exception:  # noqa: BLE001 - a failed sync must not hide the classes already saved
            logger.exception('Class table sync failed')
        from workflow.services import allowed_template_ids, restrict_to_classes
        # team members: only their team's classes (workflow TeamMaterialClass)
        rows = (restrict_to_classes(ClassMaster.objects.filter(is_active=True), request.user)
                .order_by('class_name', 'id')
                .values('id', 'class_name', 'noun_id', 'modifier1_id', 'modifier2_id', 'modifier3_id',
                        'noun__noun_name', 'modifier1__modifier_name', 'modifier2__modifier_name',
                        'modifier3__modifier_name'))
        rows = list(rows)
        # discipline Team Leaders: only the classes that have materials in their discipline
        template_ids = allowed_template_ids(request.user)
        if template_ids is not None:
            combos = set(ClassificationMaster.objects.filter(template_id__in=template_ids)
                         .values_list('noun_id', 'modifier1_id', 'modifier2_id', 'modifier3_id'))
            rows = [r for r in rows
                    if (r['noun_id'], r['modifier1_id'], r['modifier2_id'], r['modifier3_id']) in combos]
        return Response(rows)
