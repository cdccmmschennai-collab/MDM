import os
from pathlib import Path
import tempfile
from typing import Dict, List, Any, Tuple, Optional
from django.db.models import Subquery, OuterRef
from openpyxl import Workbook
from core.models import User
from myproject import settings
from .models import (
    ClassificationMaster, ClassificationMasterAttribute, ClassificationValue, ClassificationValueAttribute, ItemSource, MaterialGroup, ModifierMaster, NounMaster, TemplateAttribute, TemplateMaster, UomMaster, AttributeMaster, AttributeValuesUnits,
    ManufacturerDetails, ManufacturerProfile, ManufacturerReferenceDetails, DisciplineMaster, ItemCategoryMaster, UploadJob, ValueMaster
)
from .serializers import (
    ClassificationMasterDownloadSerializer, ClassificationMasterSerializer, ClassificationValueDownloadSerializer, ClassificationValueSerializer, DisciplineMasterSerializer, ItemCategoryMasterSerializer, ItemSourceSerializer, ManufacturerReferenceDetailsSerializer, MaterialGroupSerializer, ModifierMasterSerializer, NounMasterSerializer, TemplateMasterDownloadSerializer, TemplateMasterSerializer, UomMasterSerializer, AttributeMasterSerializer,
    AttributeValuesUnitsSerializer, ManufacturerDetailsSerializer,
    ManufacturerProfileSerializer, ValueMasterSerializer
)
import pandas as pd
from io import BytesIO
import re
from django.db.models import ForeignKey
from django.db import transaction
from openpyxl import load_workbook
from django.db import transaction
import re
import logging
from django.db import IntegrityError
import csv

logger = logging.getLogger(__name__)

# MODEL CONFIGURATION - Easy to extend
MODEL_CONFIG = {
    "uom": {
        "model": UomMaster,
        "display_fields": ["id", "uom_code", "uom_description", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "uom_data.xlsx"
    },
    "attribute": {
        "model": AttributeMaster,
        "display_fields": ["id", "attribute_value", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "attribute_data.xlsx"
    },
    "attribute_values_units": {
        "model": AttributeValuesUnits,
        "display_fields": ["id", "attribute_units","attribute_description", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "attribute_values_units_data.xlsx"
    },
    "manufacturer_details": {
        "model": ManufacturerDetails,
        "display_fields": ["id", "manufacturer_code", "manufacturer_name", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "manufacturer_details_data.xlsx"
    },
    "manufacturer_profile": {
        "model": ManufacturerProfile,
        "display_fields": ["id", "manufacturer_profile_ref", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "manufacturer_profile_data.xlsx"
    },
    "manufacturer-reference": {
        "model": ManufacturerReferenceDetails,
        "display_fields": [
            "id",
            "hers_number",
            "material_number",
            "manufacturer",
            "manufacturer_part_number",
            "oem_part_number",
            "oem_model_number",
            "oem_serial_number",
            "drawing_number",
            "position_number",
            "tag_number",
            "assembly_number",
            "material_status",
            # include flattened manufacturer fields for export
            "manufacturer_code",
            "manufacturer_name",
            "created_by",
            "created_date",
            "modified_by",
            "modified_date",
        ],
        "filename": "manufacturer_reference_data.xlsx"
    },
    "discipline": {
        "model": DisciplineMaster,
        "display_fields": ["id", "discipline", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "discipline.xlsx"
    },
    "item-category": {
        "model": ItemCategoryMaster,
        "display_fields": ["id", "item_category", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "item_category.xlsx"
    },
    "value-master": {
        "model": ValueMaster,
        "display_fields": ["id", "item_value_description","item_value_abbreviation", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "item_category.xlsx"
    },
    "manufacturer-reference": {
        "model": ManufacturerReferenceDetails,  
        "display_fields": [
            "id","hers_number","material_number","manufacturer_number","manufacturer_part_number","oem_part_number","oem_model_number","oem_serial_number","drawing_number",
            "position_number","tag_number","assembly_number","material_status","created_by","created_date", "modified_by","modified_date",
        ],
        "filename": "manufacturer_reference_data.xlsx"
    },
    "noun":{
        "model": NounMaster,
        "display_fields": ["id", "noun_name", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "noun_data.xlsx"
    },
    "modifier":{
        "model": ModifierMaster,
        "display_fields": ["id", "modifier_name", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "modifier_data.xlsx"
    },
    "template-master":{
        "model": TemplateMasterDownloadSerializer,
        "display_fields": ["id", "noun", "modifier1", "modifier2", "modifier3","template_id","sequence", 
                           "attributes","mandatory","shortdescind","header","classid","abbreviation",
                           "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "template_master_data.xlsx"
    },
     "classification-value":{
        "model": ClassificationValueDownloadSerializer,
        "display_fields": ["id","template_id","material_code",
                           "attributes","value","created_by", "created_date", "modified_by", "modified_date"],
        "download_display_fields": ["id","noun", "modifier1", "modifier2", "modifier3","template_id","material_code","sequence", 
                           "attributes","value","abbreviation","mandatory","shortdescind","header","classid","abbreviation","created_by", "created_date", "modified_by", "modified_date"],
        "filename": "classification_value_data.xlsx"
    },
      "classification-master":{
        "model": ClassificationMasterDownloadSerializer,
        "display_fields": ["id","noun", "modifier1", "modifier2", "modifier3","template_id","sequence", 
                           "attributes","mandatory","shortdescind","header","classid","abbreviation",
                           "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "classification_master_data.xlsx"
    },
      "material_group": {
        "model": MaterialGroup,
        "display_fields": ["id", "material_group_id","material_desc", "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "material_groups.xlsx"
    },
     "item_source": {
        "model": ItemSource,
        "display_fields": ['id','material_code','short_desc','uom','discipline','material_group', 'classification_template','company_code','basic_text','internal_comments','inspection_text','po_text', "created_by", "created_date", "modified_by", "modified_date"],
        "filename": "item_source.xlsx"
    },
}


 

class ModelTemplateHandler:    
    
    @staticmethod
    def _get_queryset_with_user_names(model_class):
        """Annotate queryset with user names"""
        return model_class.objects.annotate(
            created_by_name=Subquery(
                User.objects.filter(id=OuterRef("created_by")).values("username")[:1]
            ),
            modified_by_name=Subquery(
                User.objects.filter(id=OuterRef("modified_by")).values("username")[:1]
            ),
        )
    
    @staticmethod
    def _get_display_headers(display_fields: List[str]) -> List[str]:
        """Convert field names to display headers"""
        header_map = {
            "created_by": "Created By",
            "modified_by": "Modified By",
            "created_date": "Created Date",
            "modified_date": "Modified Date",
        }
        return [header_map.get(field, field.replace("_", " ").title()) for field in display_fields]
    
    @staticmethod
    def _format_row_data(obj: Dict[str, Any], display_fields: List[str], user_map: Optional[Dict[int, str]] = None) -> List[Any]:
        """Format row data for Excel"""
        row = []
        for field in display_fields:
            value = obj.get(field, "")
            
            # Handle datetime fields
            if hasattr(value, 'strftime'):
                value = value.strftime("%Y-%m-%d %H:%M:%S")
            # Handle user name mappings — prefer annotated username, fallback to id
            elif field == "created_by":
                # Prefer annotated username, then lookup in user_map, then id
                value = obj.get("created_by_name")
                if not value:
                    cid = obj.get("created_by")
                    if cid and user_map:
                        value = user_map.get(cid)
                    else:
                        value = cid or ""
            elif field == "modified_by":
                value = obj.get("modified_by_name")
                if not value:
                    mid = obj.get("modified_by")
                    if mid and user_map:
                        value = user_map.get(mid)
                    else:
                        value = mid or ""

            # If value is an integer (id), convert to string for Excel
            if isinstance(value, int):
                value = str(value)

            row.append(value if value else "")
        return row
    
    @staticmethod
    def generate_workbook(model_type: str, request_type: str = "template") -> Tuple[Optional[Workbook], str, Optional[str]]:      
        
        
        if model_type not in MODEL_CONFIG:
            return None, "", f"Model type '{model_type}' not supported"
        
        config = MODEL_CONFIG[model_type]
        model_class = config["model"]
        display_fields = config["display_fields"]
        filename = config["filename"]
        
        wb = Workbook()
        ws = wb.active
        ws.title = f"{model_type.replace('_', ' ').title()} Data"
        
        if request_type == "data":        
            # Annotate with user names and ensure annotated fields are included in values()
            annotated_qs = ModelTemplateHandler._get_queryset_with_user_names(model_class)

            # If display_fields include the id fields, also include annotated name fields
            extra_fields = []
            if "created_by" in display_fields and "created_by_name" not in display_fields:
                extra_fields.append("created_by_name")
            if "modified_by" in display_fields and "modified_by_name" not in display_fields:
                extra_fields.append("modified_by_name")

            # For manufacturer reference model, annotate manufacturer code/name
            if model_type == "manufacturer-reference":
                annotated_qs = annotated_qs.annotate(                    
                    manufacturer_number=Subquery(
                        ManufacturerDetails.objects.filter(id=OuterRef("manufacturer")).values("manufacturer_code")[:1]
                    ),
                    manufacturer_code=Subquery(
                        ManufacturerDetails.objects.filter(id=OuterRef("manufacturer")).values("manufacturer_code")[:1]
                    ),
                    manufacturer_name=Subquery(
                        ManufacturerDetails.objects.filter(id=OuterRef("manufacturer")).values("manufacturer_name")[:1]
                    ),
                )

            # Build final values() argument list
            values_fields = tuple(display_fields) + tuple(extra_fields)
            queryset = annotated_qs.values(*values_fields)
            headers = ModelTemplateHandler._get_display_headers(display_fields)
            ws.append(headers)
            
            # Build a map of user ids -> usernames for any referenced ids
            user_ids = set()
            for o in queryset:
                cb = o.get("created_by")
                mb = o.get("modified_by")
                if cb:
                    user_ids.add(cb)
                if mb:
                    user_ids.add(mb)

            user_map = {}
            if user_ids:
                users = User.objects.filter(id__in=user_ids).values("id", "username")
                user_map = {u["id"]: u["username"] for u in users}

            for obj in queryset:
                row = ModelTemplateHandler._format_row_data(obj, display_fields, user_map)
                ws.append(row)
        else:
            # For templates (used for uploads) keep raw field names so column
            # headers match model field names (e.g. 'attribute_value').
            input_fields = [
                f for f in display_fields
                if f not in ["id", "created_date", "modified_date", "created_by", "modified_by"]
            ]
            # Use raw field names as headers for template files
            ws.append(input_fields)
        
        return wb, filename, None

    @staticmethod
    def process_upload(model_type: str, file_obj, user) -> Tuple[Optional[bytes], str, int, int, Optional[str]]:
        
        if model_type not in MODEL_CONFIG:
            return None, "", 0, 0, f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]
        display_fields = config["display_fields"]

        upload_fields = [
            f for f in display_fields
            if f not in ("id", "created_date", "modified_date", "created_by", "modified_by")
        ]

        serializer_map = {
            "uom": UomMasterSerializer,
            "attribute": AttributeMasterSerializer,
            "attribute_values_units": AttributeValuesUnitsSerializer,
            "manufacturer_details": ManufacturerDetailsSerializer,
            "manufacturer_profile": ManufacturerProfileSerializer,
            "discipline": DisciplineMasterSerializer,
            "item-category": ItemCategoryMasterSerializer,
            "value-master": ValueMasterSerializer,
            "manufacturer-reference": ManufacturerReferenceDetailsSerializer,
            "noun": NounMasterSerializer,
            "modifier": ModifierMasterSerializer,
            "matrial_group":MaterialGroupSerializer
        }

        serializer_cls = serializer_map.get(model_type)
        if not serializer_cls:
            return None, "", 0, 0, f"No serializer defined for '{model_type}'"

        try:
            df = pd.read_excel(file_obj, engine="openpyxl", dtype=str)
        except Exception as e:
            return None, "", 0, 0, f"Failed to read uploaded file: {e}"

        report_rows = []
        success_count = 0
        failed_count = 0
        objects_buffer = []

        NULLABLE_FIELDS = {
            "hers_number", "material_number", "oem_part_number",
            "oem_model_number", "oem_serial_number", "drawing_number",
            "position_number", "tag_number", "assembly_number",
            "material_status"
        }

        # Cache manufacturers once (VERY IMPORTANT)
        manufacturer_map = {}
        if model_type == "manufacturer-reference":
            manufacturer_map = {
                str(m.manufacturer_code).strip(): m.id
                for m in ManufacturerDetails.objects.all()
            }

        try:
            with transaction.atomic():  # 🔥 guarantees ALL or NOTHING

                for row in df.to_dict(orient="records"):
                    data = {}

                    for col in upload_fields:
                        val = row.get(col)
                        if pd.isna(val):
                            val = None
                        data[col] = str(val).strip() if isinstance(val, str) else val

                    for field in NULLABLE_FIELDS:
                        if data.get(field) in ("", None):
                            data[field] = None

                    # Manufacturer-reference normalization
                    if model_type == "manufacturer-reference":
                        mn = data.get("material_number")
                        if mn:
                            data["material_number"] = re.sub(r"\D", "", str(mn))

                        manu_code = data.get("manufacturer_number")
                        if manu_code:
                            manu_id = manufacturer_map.get(str(manu_code).strip())
                            if not manu_id:
                                report_rows.append({
                                    **data,
                                    "status": "Failed",
                                    "reason": f"Manufacturer '{manu_code}' not found"
                                })
                                failed_count += 1
                                continue

                            data["manufacturer"] = manu_id
                            data.pop("manufacturer_number", None)

                    serializer = serializer_cls(data=data)
                    if not serializer.is_valid():
                        report_rows.append({
                            **data,
                            "status": "Failed",
                            "reason": serializer.errors
                        })
                        failed_count += 1
                        continue

                    objects_buffer.append(
                        model_class(
                            **serializer.validated_data,
                            created_by=user.id,
                            modified_by=user.id
                        )
                    )

                    if len(objects_buffer) == 200:
                        model_class.objects.bulk_create(objects_buffer)
                        success_count += len(objects_buffer)
                        objects_buffer.clear()

                if objects_buffer:
                    model_class.objects.bulk_create(objects_buffer)
                    success_count += len(objects_buffer)

        except Exception as e:
            # 🔥 FULL rollback happens here
            return None, "", 0, 0, str(e)

        #Generate upload report
        result_df = pd.DataFrame(report_rows)
        output = BytesIO()
        result_df.to_excel(output, index=False)
        output.seek(0)

        filename = f"{model_type}_upload_report.xlsx"
        return None, "", success_count, failed_count, None  


    @staticmethod
    def process_upload_large(job_id, model_type: str, file_obj, user):

        if model_type not in MODEL_CONFIG:
            return None, "", 0, 0, f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]
        display_fields = config["display_fields"]

        upload_fields = [
            f for f in display_fields
            if f not in ("id", "created_date", "modified_date", "created_by", "modified_by")
        ]

        serializer_map = {
            "uom": UomMasterSerializer,
            "attribute": AttributeMasterSerializer,
            "attribute_values_units": AttributeValuesUnitsSerializer,
            "manufacturer_details": ManufacturerDetailsSerializer,
            "manufacturer_profile": ManufacturerProfileSerializer,
            "discipline": DisciplineMasterSerializer,
            "item-category": ItemCategoryMasterSerializer,
            "value-master": ValueMasterSerializer,
            "manufacturer-reference": ManufacturerReferenceDetailsSerializer,
            "noun": NounMasterSerializer,
            "modifier": ModifierMasterSerializer,
            "material_group":MaterialGroupSerializer,
            "item_source":ItemSourceSerializer,            
        }

        serializer_cls = serializer_map.get(model_type)
        if not serializer_cls:
            return None, "", 0, 0, f"No serializer defined for '{model_type}'"
        
        logging.info(f"Processing large upload for model: {model_type}, job_id: {job_id}")

        # 🔥 STREAMING EXCEL LOAD (SAFE)
        try:            
            wb = load_workbook(file_obj, read_only=True)
            ws = wb.active
        except Exception as e:
            return None, "", 0, 0, f"Failed to read Excel file: {e}"

        # Header validation        
        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        headers = [h.strip() if h else "" for h in header_row]
        
        if headers != upload_fields:
            wb.close()
            return None, "", 0, 0, "Excel headers do not match expected template"
        
         # REPORT EXCEL
        report_wb = Workbook()
        report_ws = report_wb.active
        report_ws.append(upload_fields + ["Upload_Status", "Reason"])

        NULLABLE_FIELDS = {
            "hers_number", "material_number", "oem_part_number",
            "oem_model_number", "oem_serial_number", "drawing_number",
            "position_number", "tag_number", "assembly_number",
            "material_status"
        }

        # Cache manufacturers once
        manufacturer_map = {}
        if model_type == "manufacturer-reference":
            manufacturer_map = {
                str(m.manufacturer_code).strip(): m.id
                for m in ManufacturerDetails.objects.all()
            }

        success_count = 0
        failed_count = 0
        row_counter = 0
        objects_buffer = []
        seen_keys = set()

        BATCH_SIZE = 500

        unique_fields = [
        field.name
        for field in model_class._meta.fields
        if field.unique and not field.primary_key
        ]

        seen_unique_values = {field: set() for field in unique_fields}

        for excel_row, row in enumerate(ws.iter_rows(min_row=2), start=2):
            row_counter += 1
            data = {}

            # ✅ SKIP COMPLETELY EMPTY ROWS
            #if not any(cell not in (None, "", " ") for cell in row):
            #    continue

            try:
                for idx, field in enumerate(upload_fields):
                    cell  = row[idx] if idx < len(row) else None
                    if cell is None or cell.value is None:
                        val = None
                    # elif cell.number_format and '%' in cell.number_format:
                    #     val = f"{cell.value * 100:.2f}%"  # Formats 0.0002 back to '0.02%'
                    else:
                        val = str(cell.value)
                    data[field] = val

                for field in NULLABLE_FIELDS:
                    if data.get(field) in ("", None):
                        data[field] = None

                if model_type == "manufacturer-reference":
                    mn = data.get("material_number")
                    if mn:
                        data["material_number"] = re.sub(r"\D", "", str(mn))

                    manu_code = data.get("manufacturer_number")
                    if manu_code:
                        manu_id = manufacturer_map.get(str(manu_code).strip())
                        if not manu_id:
                            raise ValueError("Invalid manufacturer")

                        data["manufacturer"] = manu_id
                        data.pop("manufacturer_number", None)

                serializer = serializer_cls(data=data)
                if not serializer.is_valid():
                    raise ValueError(serializer.errors)
                
                for field in unique_fields:
                    value = serializer.validated_data.get(field)
                    if value in seen_unique_values[field]:
                        raise ValueError(f"Duplicate {field} found in Excel file")
                    seen_unique_values[field].add(value)

               

                objects_buffer.append(
                    model_class(
                        **serializer.validated_data,
                        created_by=user,
                        modified_by=user
                    )
                )
                string_row = [
                    str(cell.value).strip() if cell and cell.value is not None else ""
                    for cell in row
                ]

                report_ws.append(string_row  + ["Success", ""])
                success_count += 1               

            except Exception as e:
                string_row = [
                     str(cell.value).strip() if cell and cell.value is not None else ""
                    for cell in row
                ]
                report_ws.append(string_row + ["Failed", str(e)])
                failed_count += 1
                continue

            if len(objects_buffer) >= BATCH_SIZE:
                try:
                    logging.info(f"Bulk inserting {len(objects_buffer)} records at row {excel_row} for job_id: {job_id}")
                    model_class.objects.bulk_create(objects_buffer)
                except IntegrityError as e:
                    logging.warning("Bulk insert failed, falling back to row-by-row insert"  )                    
                finally:
                    objects_buffer.clear()
                    seen_keys=set()
                
                UploadJob.objects.filter(job_id=job_id).update(processed_rows=row_counter,success_count=success_count,failed_count=failed_count)

        if objects_buffer:
            try:
                logging.info(f"Final bulk insert of {len(objects_buffer)} records for job_id: {job_id}")
                model_class.objects.bulk_create(objects_buffer)
            except IntegrityError as e:
                logging.warning("Final bulk insert failed, falling back to row-by-row insert")

        UploadJob.objects.filter(job_id=job_id).update(processed_rows=row_counter,success_count=success_count,failed_count=failed_count)
        wb.close()
        

        report_filename = f"upload_report_{job_id}.xlsx"
        report_path = os.path.join(settings.UPLOAD_DIR,report_filename)
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        report_wb.save(report_path)

        UploadJob.objects.filter(job_id=job_id).update(report_file=str(report_path),error="custome error for testing")

        return report_path, report_filename, success_count, failed_count, None

    
    @staticmethod
    def process_upload_large_streaming_denormalized(job_id, model_type: str, file_obj, user):

        if model_type not in MODEL_CONFIG:
            return None, "", 0, 0, f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]        
        display_fields = config["display_fields"]

        upload_fields = [
            f for f in display_fields
            if f not in ("id", "created_date", "modified_date", "created_by", "modified_by","template_id")
        ]
       
        
        logging.info(f"Processing large upload for model: {model_type}, job_id: {job_id}")

        # 🔥 STREAMING EXCEL LOAD (SAFE)
        try:            
            wb = load_workbook(file_obj, read_only=True)
            ws = wb.active
        except Exception as e:
            return None, "", 0, 0, f"Failed to read Excel file: {e}"

        # Header validation        
        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        headers = [h.strip() if h else "" for h in header_row]
        
        if headers != upload_fields:
            wb.close()
            return None, "", 0, 0, "Excel headers do not match expected template"
        
         # REPORT EXCEL
        report_wb = Workbook()
        report_ws = report_wb.active
        report_ws.append(upload_fields + ["Upload_Status", "Reason"])   
        
        success_rows = 0
        failed_rows = 0
        success_templates = 0

        current_template_key = None
        current_template_data = None
        current_attributes = []
        current_row_cache = []  # keep original rows for reporting

        def clean_fk(value):
            if value is None:
                return None
            if isinstance(value, str):
                value = value.strip()
                if value in ("", "-", "--"):
                    return None
            return int(value)

        def make_template_key(row):
            return (row[0],clean_fk(row[1]), clean_fk(row[2]), clean_fk(row[3]))
        
        def validate_template(template_data, attrs):
            # 1️⃣ Template serializer validation
            template_data['attributes'] = attrs
            serializer = TemplateMasterSerializer(data=template_data)
            serializer.is_valid(raise_exception=True)            
            if not attrs:
                raise ValueError("Template must have at least one attribute")
            sequences = [a["sequence_number"] for a in attrs]
            if len(sequences) != len(set(sequences)):
                raise ValueError("Duplicate sequence numbers found")

        
        def save_current_template():
            nonlocal success_templates, success_rows, failed_rows

            if not current_template_data or not current_attributes:
                return

            try:
                validate_template(current_template_data, current_attributes)

                with transaction.atomic():
                    template = TemplateMaster.objects.create(
                        noun_id=current_template_data["noun"],
                        modifier1_id=current_template_data["modifier1"],
                        modifier2_id=current_template_data["modifier2"],
                        modifier3_id=current_template_data["modifier3"],                        
                        created_by=user,
                        modified_by=user
                    )
                    TemplateAttribute.objects.bulk_create(
                        [
                            TemplateAttribute(
                                template=template,
                                attribute_id=a["attribute"],                               
                                sequence_number=a["sequence_number"],
                                mandatory=a["mandatory"],
                                shortdescind=a["shortdescind"],
                                header=a["header"],
                                classid=a["classid"],
                                abbreviation=a["abbreviation"]
                            )
                            for a in current_attributes
                        ],
                        batch_size=500
                    )

                # ✅ Mark all rows for this template as SUCCESS
                for r in current_row_cache:
                    report_ws.append(list(r) + ["SUCCESS", ""])
                    success_rows += 1

                success_templates += 1

            except Exception as e:
                logging.exception("Template save failed")

                for r in current_row_cache:
                    report_ws.append(list(r) + ["FAILED", str(e)])
                    failed_rows += 1
                    
    
        for row_index, row in enumerate( ws.iter_rows(min_row=2, values_only=True),start=2):            
            if not any(row):
                continue

            try:
                template_key = make_template_key(row)

                # 🔁 New template → save old
                if current_template_key and template_key != current_template_key:
                    save_current_template()
                    current_attributes.clear()
                    current_row_cache.clear()

                # 🆕 New template init
                if template_key != current_template_key:
                    current_template_key = template_key
                    current_template_data = {
                        "noun": clean_fk(row[0]),
                        "modifier1": clean_fk(row[1]),
                        "modifier2": clean_fk(row[2]),
                        "modifier3": clean_fk(row[3])
                    }

                # Attribute validation
                if row[4] is None or row[5] is None:
                    raise ValueError("Sequence or Attribute missing")

                current_attributes.append({
                    "sequence_number": int(row[4]),
                    "attribute": int(row[5]),
                    "mandatory": int(row[6]),
                    "shortdescind": int(row[7]),
                    "header": int(row[8]),
                    "classid": row[9] or "",
                    "abbreviation": row[10] or ""                    

                })

                current_row_cache.append(row)

            except Exception as e:
                report_ws.append(list(row) + ["FAILED", str(e)])
                failed_rows += 1

        # ---------- SAVE LAST TEMPLATE ----------
        save_current_template()
        wb.close()

        # ---------- SAVE REPORT ----------
        report_filename = f"upload_report_{job_id}.xlsx"
        report_path = os.path.join(settings.UPLOAD_DIR, report_filename)
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        report_wb.save(report_path)

        return report_path, report_filename, success_rows, failed_rows, None
    
    @staticmethod
    def process_upload_large_streaming_denormalized_classification(job_id, model_type: str, file_obj, user):

        if model_type not in MODEL_CONFIG:
            return None, "", 0, 0, f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]        
        display_fields = config["display_fields"]

        upload_fields = [
            f for f in display_fields
            if f not in ("id", "created_date", "modified_date", "created_by", "modified_by") 
        ]
       
        
        logging.info(f"Processing large upload for model: {model_type}, job_id: {job_id}")

        # 🔥 STREAMING EXCEL LOAD (SAFE)
        try:            
            wb = load_workbook(file_obj, read_only=True)
            ws = wb.active
        except Exception as e:
            return None, "", 0, 0, f"Failed to read Excel file: {e}"

        # Header validation        
        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        headers = [h.strip() if h else "" for h in header_row]
        
        if headers != upload_fields:
            wb.close()
            return None, "", 0, 0, "Excel headers do not match expected template"
        
         # REPORT EXCEL
        report_wb = Workbook()
        report_ws = report_wb.active
        report_ws.append(upload_fields + ["Upload_Status", "Reason"])   
        
        success_rows = 0
        failed_rows = 0
        success_templates = 0

        current_template_key = None
        current_template_data = None
        current_attributes = []
        current_row_cache = []  # keep original rows for reporting

        def clean_fk(value):
            if value is None:
                return None
            if isinstance(value, str):
                value = value.strip()
                if value in ("", "-", "--"):
                    return None
            return int(value)

        def make_template_key(row):
            return (row[0],clean_fk(row[1]), clean_fk(row[2]), clean_fk(row[3]))
        
        def validate_template(template_data, attrs):
            # 1️⃣ Template serializer validation
            template_data['attributes'] = attrs
            serializer = ClassificationValueSerializer(data=template_data)
            serializer.is_valid(raise_exception=True)            
            if not attrs:
                raise ValueError("Template must have at least one attribute")
            sequences = [a["sequence_number"] for a in attrs]
            if len(sequences) != len(set(sequences)):
                raise ValueError("Duplicate sequence numbers found")

        
        def save_current_template():
            nonlocal success_templates, success_rows, failed_rows

            if not current_template_data or not current_attributes:
                return

            try:
                validate_template(current_template_data, current_attributes)

                with transaction.atomic():
                    template = ClassificationValue.objects.create(
                        noun_id=current_template_data["noun"],
                        modifier1_id=current_template_data["modifier1"],
                        modifier2_id=current_template_data["modifier2"],
                        modifier3_id=current_template_data["modifier3"], 
                        template_id=current_template_data["template_id"],                       
                        created_by=user,
                        modified_by=user
                    )
                    ClassificationValueAttribute.objects.bulk_create(
                        [
                            ClassificationValueAttribute(
                                template=template,
                                attribute_id=a["attribute"],     
                                value_id=a["value"],                          
                                sequence_number=a["sequence_number"],
                                mandatory=a["mandatory"],
                                shortdescind=a["shortdescind"],
                                header=a["header"],
                                classid=a["classid"],
                                abbreviation=a["abbreviation"]
                            )
                            for a in current_attributes
                        ],
                        batch_size=500
                    )

                # ✅ Mark all rows for this template as SUCCESS
                for r in current_row_cache:
                    report_ws.append(list(r) + ["SUCCESS", ""])
                    success_rows += 1

                success_templates += 1

            except Exception as e:
                logging.exception("Template save failed")

                for r in current_row_cache:
                    report_ws.append(list(r) + ["FAILED", str(e)])
                    failed_rows += 1
                    
    
        for row_index, row in enumerate( ws.iter_rows(min_row=2, values_only=True),start=2):            
            if not any(row):
                continue

            try:
                template_key = make_template_key(row)

                # 🔁 New template → save old
                if current_template_key and template_key != current_template_key:
                    save_current_template()
                    current_attributes.clear()
                    current_row_cache.clear()

                # 🆕 New template init
                if template_key != current_template_key:
                    current_template_key = template_key
                    current_template_data = {
                        "noun": clean_fk(row[0]),
                        "modifier1": clean_fk(row[1]),
                        "modifier2": clean_fk(row[2]),
                        "modifier3": clean_fk(row[3]),
                        "template_id": clean_fk(row[4])
                    }

                # Attribute validation
                if row[5] is None or row[6] is None:
                    raise ValueError("Sequence or Attribute missing")

                current_attributes.append({
                    "sequence_number": int(row[5]),
                    "attribute": int(row[6]),
                    "value": int(row[7]),
                    "mandatory": int(row[8]),
                    "shortdescind": int(row[9]),
                    "header": int(row[10]),
                    "classid": row[11] or "",
                    "abbreviation": row[12] or ""                    

                })

                current_row_cache.append(row)

            except Exception as e:
                report_ws.append(list(row) + ["FAILED", str(e)])
                failed_rows += 1

        # ---------- SAVE LAST TEMPLATE ----------
        save_current_template()
        wb.close()

        # ---------- SAVE REPORT ----------
        report_filename = f"upload_report_{job_id}.xlsx"
        report_path = os.path.join(settings.UPLOAD_DIR, report_filename)
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        report_wb.save(report_path)

        return report_path, report_filename, success_rows, failed_rows, None
    
    @staticmethod
    def process_upload_large_streaming_denormalized_classification_master(job_id, model_type: str, file_obj, user):

        if model_type not in MODEL_CONFIG:
            return None, "", 0, 0, f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]        
        display_fields = config["display_fields"]

        upload_fields = [
            f for f in display_fields
            if f not in ("id", "created_date", "modified_date", "created_by", "modified_by") 
        ]
       
        
        logging.info(f"Processing large upload for model: {model_type}, job_id: {job_id}")

        # 🔥 STREAMING EXCEL LOAD (SAFE)
        try:            
            wb = load_workbook(file_obj, read_only=True)
            ws = wb.active
        except Exception as e:
            return None, "", 0, 0, f"Failed to read Excel file: {e}"

        # Header validation        
        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        headers = [h.strip() if h else "" for h in header_row]
        
        if headers != upload_fields:
            wb.close()
            return None, "", 0, 0, "Excel headers do not match expected template"
        
         # REPORT EXCEL
        report_wb = Workbook()
        report_ws = report_wb.active
        report_ws.append(upload_fields + ["Upload_Status", "Reason"])   
        
        success_rows = 0
        failed_rows = 0
        success_templates = 0

        current_template_key = None
        current_template_data = None
        current_attributes = []
        current_row_cache = []  # keep original rows for reporting

        def clean_fk(value):
            if value is None:
                return None
            if isinstance(value, str):
                value = value.strip()
                if value in ("", "-", "--"):
                    return None
            return int(value)
        def safe_int(value, default=0):
            if value in (None, '', ' '):
                return default
            return int(value)

        def make_template_key(row):
            return (row[0],clean_fk(row[1]), clean_fk(row[2]), clean_fk(row[3]),row[4])
        
        def validate_template(template_data, attrs):
            # 1️⃣ Template serializer validation
            template_data['attributes'] = attrs
            serializer = ClassificationMasterSerializer(data=template_data)
            serializer.is_valid(raise_exception=True)            
            if not attrs:
                raise ValueError("Template must have at least one attribute")
            sequences = [a["sequence_number"] for a in attrs]
            if len(sequences) != len(set(sequences)):
                raise ValueError("Duplicate sequence numbers found")

        
        def save_current_template():
            nonlocal success_templates, success_rows, failed_rows

            if not current_template_data or not current_attributes:
                return

            try:
                validate_template(current_template_data, current_attributes)

                with transaction.atomic():
                    template = ClassificationMaster.objects.create(
                        noun_id=current_template_data["noun"],
                        modifier1_id=current_template_data["modifier1"],
                        modifier2_id=current_template_data["modifier2"],
                        modifier3_id=current_template_data["modifier3"], 
                        template_id=current_template_data["template_id"],                       
                        created_by=user,
                        modified_by=user
                    )
                    ClassificationMasterAttribute.objects.bulk_create(
                        [
                            ClassificationMasterAttribute(
                                template=template,
                                attribute_id=a["attribute"],                                                         
                                sequence_number=a["sequence_number"],
                                mandatory=safe_int(a["mandatory"]),
                                shortdescind=safe_int(a["shortdescind"]),
                                header=safe_int(a["header"]),
                                classid=a["classid"],
                                abbreviation=a["abbreviation"]
                            )
                            for a in current_attributes
                        ],
                        batch_size=500
                    )

                # ✅ Mark all rows for this template as SUCCESS
                for r in current_row_cache:
                    report_ws.append(list(r) + ["SUCCESS", ""])
                    success_rows += 1

                success_templates += 1

            except Exception as e:
                logging.exception("Template save failed")

                for r in current_row_cache:
                    report_ws.append(list(r) + ["FAILED", str(e)])
                    failed_rows += 1
                    
    
        for row_index, row in enumerate( ws.iter_rows(min_row=2, values_only=True),start=2):            
            if not any(row):
                continue

            try:
                template_key = make_template_key(row)

                # 🔁 New template → save old
                if current_template_key and template_key != current_template_key:
                    save_current_template()
                    current_attributes.clear()
                    current_row_cache.clear()

                # 🆕 New template init
                if template_key != current_template_key:
                    current_template_key = template_key
                    current_template_data = {
                        "noun": clean_fk(row[0]),
                        "modifier1": clean_fk(row[1]),
                        "modifier2": clean_fk(row[2]),
                        "modifier3": clean_fk(row[3]),
                        "template_id": clean_fk(row[4])
                    }

                # Attribute validation
                if row[5] is None or row[6] is None:
                    raise ValueError("Sequence or Attribute missing")

                current_attributes.append({
                    "sequence_number": int(row[5]),
                    "attribute": int(row[6]),                    
                    "mandatory": safe_int(row[7]),
                    "shortdescind": safe_int(row[8]),
                    "header": safe_int(row[9]),
                    "classid": row[10] or "",
                    "abbreviation": row[11] or ""                    

                })

                current_row_cache.append(row)

            except Exception as e:
                report_ws.append(list(row) + ["FAILED", str(e)])
                failed_rows += 1

        # ---------- SAVE LAST TEMPLATE ----------
        save_current_template()
        wb.close()

        # ---------- SAVE REPORT ----------
        report_filename = f"upload_report_{job_id}.xlsx"
        report_path = os.path.join(settings.UPLOAD_DIR, report_filename)
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        report_wb.save(report_path)

        return report_path, report_filename, success_rows, failed_rows, None
    
    @staticmethod
    def process_upload_large_streaming_denormalized_classification_value(job_id, model_type: str, file_obj, user):

        if model_type not in MODEL_CONFIG:
            return None, "", 0, 0, f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]        
        display_fields = config["display_fields"]

        upload_fields = [
            f for f in display_fields
            if f not in ("id", "created_date", "modified_date", "created_by", "modified_by") 
        ]
       
        
        logging.info(f"Processing large upload for model: {model_type}, job_id: {job_id}")

        # 🔥 STREAMING EXCEL LOAD (SAFE)
        try:            
            wb = load_workbook(file_obj, read_only=True)
            ws = wb.active
        except Exception as e:
            return None, "", 0, 0, f"Failed to read Excel file: {e}"

        # Header validation        
        header_row = next(ws.iter_rows(min_row=1, max_row=1, values_only=True))
        headers = [h.strip() if h else "" for h in header_row]
        
        if headers != upload_fields:
            wb.close()
            return None, "", 0, 0, "Excel headers do not match expected template"
        
         # REPORT EXCEL
        report_wb = Workbook()
        report_ws = report_wb.active
        report_ws.append(upload_fields + ["Upload_Status", "Reason"])   
        
        success_rows = 0
        failed_rows = 0
        success_templates = 0

        current_template_key = None
        current_template_data = None
        current_attributes = []
        current_row_cache = []  # keep original rows for reporting

        def clean_fk(value):
            if value is None:
                return None
            if isinstance(value, str):
                value = value.strip()
                if value in ("", "-", "--"):
                    return None
            return int(value)

        def make_template_key(row):
            return (clean_fk(row[0]),clean_fk(row[1]))
        
        def validate_against_classification_master(template_data):          

            def normalize(val):
                return None if val in (None, '', '0') else val

            noun = template_data.get("noun")
            modifier1 = normalize(template_data.get("modifier1"))
            modifier2 = normalize(template_data.get("modifier2"))
            modifier3 = normalize(template_data.get("modifier3"))
            template_id = template_data.get("template_id")

            if not noun or not template_id:
                raise ValueError("Noun and template_id are required to validate Classification Master.")

            qs = ClassificationMaster.objects.filter(
                noun_id=noun,
                template_id=template_id
            )

            # Modifier 1
            qs = qs.filter(
                modifier1__isnull=True if modifier1 is None else False,
                modifier1_id=modifier1 if modifier1 is not None else None
            )

            # Modifier 2
            qs = qs.filter(
                modifier2__isnull=True if modifier2 is None else False,
                modifier2_id=modifier2 if modifier2 is not None else None
            )

            # Modifier 3
            qs = qs.filter(
                modifier3__isnull=True if modifier3 is None else False,
                modifier3_id=modifier3 if modifier3 is not None else None
            )

            if not qs.exists():
                raise ValueError("Uploaded noun, modifiers, and template do not match any Classification Master definition.")
            
        def validate_against_item_source(template_data):
            #check itemsource template id and materialcode is equal
            item_code = template_data.get("item_code")
            template_id = template_data.get("template_id")
            template_obj = ItemSource.objects.filter(material_code=template_data["item_code"])
            if not ItemSource.objects.filter(material_code=item_code,classification_template_id=template_id).exists():
                raise ValueError(f"The combination of material code {item_code} and template {template_id} is not found in item source.")
        
        def validate_template(template_data, attrs):
            # 1️⃣ Template serializer validation
            template_data['attributes'] = attrs
            serializer = ClassificationValueSerializer(data=template_data)
            serializer.is_valid(raise_exception=True)            
            
            if not attrs:
                raise ValueError("Template must have at least one attribute")
            
            sequences = [a["sequence_number"] for a in attrs]
            if len(sequences) != len(set(sequences)):
                raise ValueError("Duplicate sequence numbers found")   
            
            errors = []
            for attr in current_attributes:
                attr_id = attr.get('attribute')
                value = attr.get('value')
                mandatory = attr.get('mandatory')
                if mandatory and value in (None, ''):
                    errors.append( f"Value is required for mandatory attribute {attr_id}.")
                
                if errors:
                    raise ValueError(errors)
            
           
            validate_against_item_source(template_data)            
            validate_against_classification_master(template_data)
            
            
        def getAttributeFromclasificationMaster(template_data,current_attributes):
            cm_attr_map = {}
            template_obj = ClassificationMaster.objects.filter(template_id=template_data["template_id"])
            if not template_obj:
                 raise ValueError( "template id is not found in  classification master.")   

            cm_attrs = ClassificationMasterAttribute.objects.filter(
                template_id=template_obj.first().id).values(
                'attribute_id',
                 'sequence_number',
                'mandatory',
                'shortdescind',
                'header',
                'classid',
                'abbreviation'
            )

            master_list = sorted( cm_attrs, key=lambda x: x['sequence_number'])
            upload_list = sorted(current_attributes,key=lambda x: x['sequence_number'])

            if len(upload_list) != len(master_list):
                raise ValueError(
                    f"Attribute count mismatch. "
                    f"Expected {len(master_list)} attributes, "
                    f"but found {len(upload_list)} in upload."
                )
            

            for ca in cm_attrs:
                cm_attr_map[ca['attribute_id']] = ca

            if not cm_attr_map:
                raise ValueError( "No attributes are configured for the selected classification template.")       
            
            for attr in current_attributes:
                cm_attr = cm_attr_map.get(attr.get('attribute'))
                if not cm_attr:
                    raise ValueError(f"Attribute {attr.get('attribute')} is not mapped to this classification template." )                
                attr['mandatory'] = cm_attr['mandatory']
                attr['shortdescind'] = cm_attr['shortdescind']
                attr['header'] = cm_attr['header']
                attr['classid'] = cm_attr['classid'] or ""
                attr['abbreviation'] = cm_attr['abbreviation'] or ""
                attr['sequence_number'] = cm_attr['sequence_number']

            #update noun,modifier1,modifier2,modifier3 from classification master
            template_data['noun'] = template_obj.first().noun_id
            template_data['modifier1'] = template_obj.first().modifier1_id
            template_data['modifier2'] = template_obj.first().modifier2_id
            template_data['modifier3'] = template_obj.first().modifier3_id

            errors = []
            upload_list = sorted(current_attributes,key=lambda x: x['sequence_number'])
            for master, uploaded in zip(master_list, upload_list):          
                if master['attribute_id'] != uploaded['attribute']:
                    errors.append(
                        f"Attribute mismatch at sequence {master['sequence_number']}: "
                        f"expected attribute {master['attribute_id']} but found "
                        f"{uploaded['attribute']}."
                    )

            if errors:
                raise ValueError(errors)
            

                

        
        def save_current_template():
            nonlocal success_templates, success_rows, failed_rows

            if not current_template_data or not current_attributes:
                return

            try:
                getAttributeFromclasificationMaster(current_template_data, current_attributes)
                validate_template(current_template_data, current_attributes)

                with transaction.atomic():
                    template = ClassificationValue.objects.create(
                        noun_id=current_template_data["noun"],
                        modifier1_id=current_template_data["modifier1"],
                        modifier2_id=current_template_data["modifier2"],
                        modifier3_id=current_template_data["modifier3"], 
                        template_id= current_template_data["template_id"],   
                        item_code_id=current_template_data["item_code"],
                        created_by=user,
                        modified_by=user
                    )
                    ClassificationValueAttribute.objects.bulk_create(
                        [
                            ClassificationValueAttribute(
                                template=template,
                                attribute_id=a["attribute"],   
                                value_id=a["value"],                                                      
                                sequence_number=a["sequence_number"],
                                mandatory=a["mandatory"],
                                shortdescind=a["shortdescind"],
                                header=a["header"],
                                classid=a["classid"],
                                abbreviation=a["abbreviation"]
                            )
                            for a in current_attributes
                        ],
                        batch_size=500
                    )

                # ✅ Mark all rows for this template as SUCCESS
                for r in current_row_cache:
                    report_ws.append(list(r) + ["SUCCESS", ""])
                    success_rows += 1

                success_templates += 1

            except Exception as e:
                logging.exception("Template save failed")

                for r in current_row_cache:
                    report_ws.append(list(r) + ["FAILED", str(e)])
                    failed_rows += 1
                    
    
        for row_index, row in enumerate( ws.iter_rows(min_row=2, values_only=True),start=2):            
            if not any(row):
                continue

            try:
                template_key = make_template_key(row)

                # 🔁 New template → save old
                if current_template_key and template_key != current_template_key:
                    save_current_template()
                    current_attributes.clear()
                    current_row_cache.clear()

                # 🆕 New template init
                if template_key != current_template_key:
                    current_template_key = template_key
                    current_template_data = {
                        "noun": None,
                        "modifier1": None,
                        "modifier2": None,
                        "modifier3": None,
                        "template_id": clean_fk(row[0]),
                        "item_code": clean_fk(row[1])
                    }

                # Attribute validation
                if row[2] is None:
                    raise ValueError("Attribute missing")
                # Empty value cell -> NULL (kept empty, no placeholder value needed in the file).
                # Mandatory attributes still require a value (validate_template).
            # i want to assing mnadatory,shortdescind,header,classid,abbreviation from classification master
                current_attributes.append({
                    "sequence_number": 0,
                    "attribute": int(row[2]),
                    "value": clean_fk(row[3]),
                    "mandatory": 0,
                    "shortdescind":0,
                    "header": 0,
                    "classid":  "",
                    "abbreviation":  ""                    
                })

                current_row_cache.append(row)

            except Exception as e:
                report_ws.append(list(row) + ["FAILED", str(e)])
                failed_rows += 1

        # ---------- SAVE LAST TEMPLATE ----------
        save_current_template()
        wb.close()

        # ---------- SAVE REPORT ----------
        report_filename = f"upload_report_{job_id}.xlsx"
        report_path = os.path.join(settings.UPLOAD_DIR, report_filename)
        os.makedirs(os.path.dirname(report_path), exist_ok=True)
        report_wb.save(report_path)

        return report_path, report_filename, success_rows, failed_rows, None
    
    @staticmethod
    def generate_denormalized_workbook(model_type: str, request_type: str = "template") -> Tuple[Optional[Workbook], str, Optional[str]]:      
        
        
        if model_type not in MODEL_CONFIG:
            return None, "", f"Model type '{model_type}' not supported"
        
        config = MODEL_CONFIG[model_type]
        model_class = config["model"]
        display_fields = config["display_fields"]
        filename = config["filename"]
        
        # if model_type =='classification-value':
        #     display_fields = config["download_display_fields"];
        

        template_model_map = {
            "template-master": TemplateMaster,
            "classification-value": ClassificationValue ,
            "classification-master": ClassificationMaster            
        }

        # Define attribute model mappings (extend MODEL_CONFIG if needed)
        attribute_model_map = {
            "template-master": TemplateAttribute,
            "classification-value": ClassificationValueAttribute,
            "classification-master": ClassificationMasterAttribute            
        }
        attribute_model = attribute_model_map.get(model_type)
        if not attribute_model:
            return None, "", f"No attribute model defined for '{model_type}'"
            
        wb = Workbook()
        ws = wb.active
        ws.title = f"{model_type.replace('_', ' ').title()} Data"
        
        if request_type == "data":        
            headers = display_fields
            ws.append(list(display_fields))     

            user_map = {}
            users = User.objects.all().values("id", "username")
            user_map = {u["id"]: u["username"] for u in users}             

            # Annotate with user names and ensure annotated fields are included in values()

            templates = template_model_map[model_type].objects.select_related(
                    'noun', 'modifier1', 'modifier2', 'modifier3'
                    ).prefetch_related('attributes__attribute')
            
            if model_type == 'classification-value':
                for template in templates:
                    for attr in template.attributes.all():
                         ws.append([                    
                            template.id,                     
                            template.noun.noun_name,
                            template.modifier1.modifier_name if template.modifier1 else "-",
                            template.modifier2.modifier_name if template.modifier2 else "-",
                            template.modifier3.modifier_name if template.modifier3 else "-",
                            template.template_id,
                            template.item_code,                                   
                            attr.sequence_number,
                            attr.attribute.attribute_value,
                            attr.value.item_value_description,                        
                            attr.value.item_value_abbreviation,                        
                            int(attr.mandatory),
                            int(attr.shortdescind),
                            int(attr.header),
                            attr.classid,
                            attr.abbreviation or "",
                            user_map.get(template.created_by, ""),
                            template.created_date,
                            user_map.get(template.modified_by, ""),
                            template.modified_date,
                        ])

            else:            
                 for template in templates:
                     for attr in template.attributes.all():  
                        ws.append([                    
                            template.id,                     
                            template.noun.noun_name,
                            template.modifier1.modifier_name if template.modifier1 else "-",
                            template.modifier2.modifier_name if template.modifier2 else "-",
                            template.modifier3.modifier_name if template.modifier3 else "-",
                            template.template_id,                                   
                            attr.sequence_number,
                            attr.attribute.attribute_value,
                            int(attr.mandatory),
                            int(attr.shortdescind),
                            int(attr.header),
                            attr.classid,
                            attr.abbreviation or "",
                            user_map.get(template.created_by, ""),
                            template.created_date,
                            user_map.get(template.modified_by, ""),
                            template.modified_date,
                        ])              
        else:
            # For templates (used for uploads) keep raw field names so column
            # headers match model field names (e.g. 'attribute_value').
            input_fields = [
                f for f in display_fields
                if f not in ["id", "created_date", "modified_date", "created_by", "modified_by"]
            ]
            # Use raw field names as headers for template files
            ws.append(input_fields)
        
        return wb, filename, None

    
    @staticmethod
    def generate_workbook_large(model_type: str, request_type: str = "template") -> Tuple[Optional[Workbook], str, Optional[str]]:

        if model_type not in MODEL_CONFIG:
            return None, "", f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]
        display_fields = config["display_fields"]
        filename = config["filename"]

        # Write only mode -> important for large exports
        wb = Workbook(write_only=True)
        ws = wb.create_sheet(title=f"{model_type.replace('_', ' ').title()} Data")

        if request_type == "data":

            annotated_qs = ModelTemplateHandler._get_queryset_with_user_names(model_class)

            extra_fields = []
            if "created_by" in display_fields and "created_by_name" not in display_fields:
                extra_fields.append("created_by_name")

            if "modified_by" in display_fields and "modified_by_name" not in display_fields:
                extra_fields.append("modified_by_name")

            # Manufacturer reference annotations
            if model_type == "manufacturer-reference":
                annotated_qs = annotated_qs.annotate(
                    manufacturer_number=Subquery(
                        ManufacturerDetails.objects.filter(
                            id=OuterRef("manufacturer")
                        ).values("manufacturer_code")[:1]
                    ),
                    manufacturer_code=Subquery(
                        ManufacturerDetails.objects.filter(
                            id=OuterRef("manufacturer")
                        ).values("manufacturer_code")[:1]
                    ),
                    manufacturer_name=Subquery(
                        ManufacturerDetails.objects.filter(
                            id=OuterRef("manufacturer")
                        ).values("manufacturer_name")[:1]
                    ),
                )

            values_fields = tuple(display_fields) + tuple(extra_fields)

            queryset = annotated_qs.values(*values_fields)

            headers = ModelTemplateHandler._get_display_headers(display_fields)
            ws.append(headers)

            # Collect user ids (small set usually)
            user_ids = set()

            for obj in queryset.iterator(chunk_size=2000):
                cb = obj.get("created_by")
                mb = obj.get("modified_by")

                if cb:
                    user_ids.add(cb)
                if mb:
                    user_ids.add(mb)

            user_map = {}
            if user_ids:
                users = User.objects.filter(id__in=user_ids).values("id", "username")
                user_map = {u["id"]: u["username"] for u in users}

            # Stream rows again
            for obj in queryset.iterator(chunk_size=2000):
                row = ModelTemplateHandler._format_row_data(obj, display_fields, user_map)
                ws.append(row)

        else:
            input_fields = [
                f for f in display_fields
                if f not in ["id", "created_date", "modified_date", "created_by", "modified_by"]
            ]

            ws.append(input_fields)

        return wb, filename, None  
    
    @staticmethod
    def generate_denormalized_workbook_large(model_type: str, request_type: str = "template") -> Tuple[Optional[Workbook], str, Optional[str]]:      
        if model_type not in MODEL_CONFIG:
            return None, "", f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]
        display_fields = config["display_fields"]
        filename = config["filename"]

        if model_type == 'classification-value':
            display_fields = config["download_display_fields"]

        template_model_map = {
            "template-master": TemplateMaster,
            "classification-value": ClassificationValue,
            "classification-master": ClassificationMaster
        }

        attribute_model_map = {
            "template-master": TemplateAttribute,
            "classification-value": ClassificationValueAttribute,
            "classification-master": ClassificationMasterAttribute
        }

        attribute_model = attribute_model_map.get(model_type)
        if not attribute_model:
            return None, "", f"No attribute model defined for '{model_type}'"

        wb = Workbook(write_only=True)
        ws = wb.create_sheet(title=f"{model_type.replace('_', ' ').title()} Data")

        if request_type == "data":

            headers = display_fields
            ws.append(list(display_fields))

            user_map = {}
            users = User.objects.all().values("id", "username")
            user_map = {u["id"]: u["username"] for u in users}

            template_queryset = template_model_map[model_type].objects.select_related(
                'noun', 'modifier1', 'modifier2', 'modifier3'
            ).order_by("id")

            chunk_size = 500
            start = 0

            while True:

                templates = template_queryset[start:start + chunk_size].prefetch_related(
                    'attributes__attribute'
                )

                templates = list(templates)

                if not templates:
                    break

                if model_type == 'classification-value':

                    for template in templates:
                        for attr in template.attributes.all():
                            ws.append([
                                template.id,
                                template.noun.noun_name,
                                template.modifier1.modifier_name if template.modifier1 else "-",
                                template.modifier2.modifier_name if template.modifier2 else "-",
                                template.modifier3.modifier_name if template.modifier3 else "-",
                                template.template_id,
                                template.item_code.material_code,
                                attr.sequence_number,
                                attr.attribute.attribute_value if attr.attribute else "",
                                attr.value.item_value_description if attr.value else "",
                                attr.value.item_value_abbreviation if attr.value else "",
                                int(attr.mandatory),
                                int(attr.shortdescind),
                                int(attr.header),
                                attr.classid,
                                attr.abbreviation or "",
                                user_map.get(template.created_by, ""),
                                template.created_date,
                                user_map.get(template.modified_by, ""),
                                template.modified_date,
                            ])

                else:

                    for template in templates:
                        for attr in template.attributes.all():
                            ws.append([
                                template.id,
                                template.noun.noun_name,
                                template.modifier1.modifier_name if template.modifier1 else "-",
                                template.modifier2.modifier_name if template.modifier2 else "-",
                                template.modifier3.modifier_name if template.modifier3 else "-",
                                template.template_id,
                                attr.sequence_number,
                                attr.attribute.attribute_value,
                                int(attr.mandatory),
                                int(attr.shortdescind),
                                int(attr.header),
                                attr.classid,
                                attr.abbreviation or "",
                                user_map.get(template.created_by, ""),
                                template.created_date,
                                user_map.get(template.modified_by, ""),
                                template.modified_date,
                            ])

                start += chunk_size

        else:

            input_fields = [
                f for f in display_fields
                if f not in ["id", "created_date", "modified_date", "created_by", "modified_by"]
            ]

            ws.append(input_fields)

        return wb, filename, None
        

    @staticmethod
    def generate_csv_large(
        model_type: str,
        request_type: str = "template"
    ) -> Tuple[Optional[str], str, Optional[str]]:

        if model_type not in MODEL_CONFIG:
            return None, "", f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        model_class = config["model"]
        display_fields = config["display_fields"]
        filename = config["filename"]

        # Change .xlsx to .csv
        filename = filename.rsplit(".", 1)[0] + ".csv"

        # CSV output path
        file_path = settings.DOWNLOAD_DIR / filename

        # Make sure download directory exists
        settings.DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

        try:

            with open(
                file_path,
                "w",
                newline="",
                encoding="utf-8-sig"
            ) as csv_file:

                writer = csv.writer(csv_file)

                if request_type == "data":

                    annotated_qs = (
                        ModelTemplateHandler
                        ._get_queryset_with_user_names(model_class)
                    )

                    extra_fields = []

                    if (
                        "created_by" in display_fields
                        and "created_by_name" not in display_fields
                    ):
                        extra_fields.append("created_by_name")

                    if (
                        "modified_by" in display_fields
                        and "modified_by_name" not in display_fields
                    ):
                        extra_fields.append("modified_by_name")

                    # Manufacturer reference annotations
                    if model_type == "manufacturer-reference":

                        annotated_qs = annotated_qs.annotate(
                            manufacturer_number=Subquery(
                                ManufacturerDetails.objects.filter(
                                    id=OuterRef("manufacturer")
                                ).values("manufacturer_code")[:1]
                            ),
                            manufacturer_code=Subquery(
                                ManufacturerDetails.objects.filter(
                                    id=OuterRef("manufacturer")
                                ).values("manufacturer_code")[:1]
                            ),
                            manufacturer_name=Subquery(
                                ManufacturerDetails.objects.filter(
                                    id=OuterRef("manufacturer")
                                ).values("manufacturer_name")[:1]
                            ),
                        )

                    values_fields = (
                        tuple(display_fields)
                        + tuple(extra_fields)
                    )

                    queryset = annotated_qs.values(*values_fields)

                    # Header
                    headers = ModelTemplateHandler._get_display_headers(
                        display_fields
                    )

                    writer.writerow(headers)

                    # Collect user IDs
                    user_ids = set()

                    for obj in queryset.iterator(chunk_size=2000):

                        cb = obj.get("created_by")
                        mb = obj.get("modified_by")

                        if cb:
                            user_ids.add(cb)

                        if mb:
                            user_ids.add(mb)

                    # User map
                    user_map = {}

                    if user_ids:

                        users = User.objects.filter(
                            id__in=user_ids
                        ).values(
                            "id",
                            "username"
                        )

                        user_map = {
                            u["id"]: u["username"]
                            for u in users
                        }

                    # Stream rows directly to CSV
                    for obj in queryset.iterator(chunk_size=2000):

                        row = ModelTemplateHandler._format_row_data(
                            obj,
                            display_fields,
                            user_map
                        )

                        writer.writerow(row)

                else:

                    input_fields = [
                        f
                        for f in display_fields
                        if f not in [
                            "id",
                            "created_date",
                            "modified_date",
                            "created_by",
                            "modified_by"
                        ]
                    ]

                    # Template header
                    writer.writerow(input_fields)

            return str(file_path), filename, None

        except Exception as e:

            return None, "", str(e)    

    @staticmethod
    def generate_denormalized_csv_large(
        model_type: str,
        request_type: str = "template"
    ) -> Tuple[Optional[str], str, Optional[str]]:

        if model_type not in MODEL_CONFIG:
            return None, "", f"Model type '{model_type}' not supported"

        config = MODEL_CONFIG[model_type]
        display_fields = config["display_fields"]
        filename = config["filename"]

        if model_type == "classification-value":
            display_fields = config["download_display_fields"]

        template_model_map = {
            "template-master": TemplateMaster,
            "classification-value": ClassificationValue,
            "classification-master": ClassificationMaster
        }

        attribute_model_map = {
            "template-master": TemplateAttribute,
            "classification-value": ClassificationValueAttribute,
            "classification-master": ClassificationMasterAttribute
        }

        attribute_model = attribute_model_map.get(model_type)

        if not attribute_model:
            return None, "", f"No attribute model defined for '{model_type}'"

        # Change extension
        filename = filename.rsplit(".", 1)[0] + ".csv"

        file_path = settings.DOWNLOAD_DIR / filename

        settings.DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

        try:

            with open(
                file_path,
                "w",
                newline="",
                encoding="utf-8-sig"
            ) as csv_file:

                writer = csv.writer(csv_file)

                if request_type == "data":

                    # Header
                    writer.writerow(list(display_fields))

                    # User map
                    users = User.objects.all().values(
                        "id",
                        "username"
                    )

                    user_map = {
                        u["id"]: u["username"]
                        for u in users
                    }

                    template_queryset = (
                        template_model_map[model_type]
                        .objects
                        .select_related(
                            "noun",
                            "modifier1",
                            "modifier2",
                            "modifier3"
                        )
                        .prefetch_related(
                            "attributes__attribute"
                        )
                        .order_by("id")
                    )

                    # Stream templates
                    for template in template_queryset.iterator(
                        chunk_size=500
                    ):

                        for attr in template.attributes.all():

                            if model_type == "classification-value":

                                writer.writerow([
                                    template.id,

                                    template.noun.noun_name,

                                    template.modifier1.modifier_name
                                    if template.modifier1
                                    else "-",

                                    template.modifier2.modifier_name
                                    if template.modifier2
                                    else "-",

                                    template.modifier3.modifier_name
                                    if template.modifier3
                                    else "-",

                                    template.template_id,

                                    template.item_code.material_code,

                                    attr.sequence_number,

                                    attr.attribute.attribute_value
                                    if attr.attribute
                                    else "",

                                    attr.value.item_value_description
                                    if attr.value
                                    else "",

                                    attr.value.item_value_abbreviation
                                    if attr.value
                                    else "",

                                    int(attr.mandatory),

                                    int(attr.shortdescind),

                                    int(attr.header),

                                    attr.classid,

                                    attr.abbreviation or "",

                                    user_map.get(
                                        template.created_by,
                                        ""
                                    ),

                                    template.created_date,

                                    user_map.get(
                                        template.modified_by,
                                        ""
                                    ),

                                    template.modified_date,
                                ])

                            else:

                                writer.writerow([
                                    template.id,

                                    template.noun.noun_name,

                                    template.modifier1.modifier_name
                                    if template.modifier1
                                    else "-",

                                    template.modifier2.modifier_name
                                    if template.modifier2
                                    else "-",

                                    template.modifier3.modifier_name
                                    if template.modifier3
                                    else "-",

                                    template.template_id,

                                    attr.sequence_number,

                                    attr.attribute.attribute_value
                                    if attr.attribute
                                    else "",

                                    int(attr.mandatory),

                                    int(attr.shortdescind),

                                    int(attr.header),

                                    attr.classid,

                                    attr.abbreviation or "",

                                    user_map.get(
                                        template.created_by,
                                        ""
                                    ),

                                    template.created_date,

                                    user_map.get(
                                        template.modified_by,
                                        ""
                                    ),

                                    template.modified_date,
                                ])

                else:

                    input_fields = [
                        f
                        for f in display_fields
                        if f not in [
                            "id",
                            "created_date",
                            "modified_date",
                            "created_by",
                            "modified_by"
                        ]
                    ]

                    writer.writerow(input_fields)

            return str(file_path), filename, None

        except Exception as e:

            return None, "", str(e)    


@staticmethod       
def cleanup_django_temp_uploads(keep=2):
    upload_dir = Path(settings.UPLOAD_DIR)

    files = sorted(
        [f for f in upload_dir.iterdir() if f.is_file()],
        key=lambda f: f.stat().st_mtime,
        reverse=True
    )

    for old_file in files[keep:]:
        try:
            old_file.unlink()
        except Exception as e:
            logger.warning(f"Could not delete file {old_file}: {e}")

            
@staticmethod 
def ensure_upload_dir():
    Path(settings.UPLOAD_DIR).mkdir(parents=True, exist_ok=True)

