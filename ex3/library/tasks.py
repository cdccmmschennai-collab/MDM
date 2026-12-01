from datetime import timezone
from venv import logger

from celery import shared_task
from django.core.files.base import ContentFile
from openpyxl import load_workbook

from core.models import User
from myproject import settings
from .models import UploadJob
from .ModelTemplate import ModelTemplateHandler

@shared_task(bind=True)
def process_upload_task(self, job_id):
    job = UploadJob.objects.get(job_id=job_id)
    job.status = 'processing'
    job.save()

    wb = load_workbook(job.file, read_only=True)
    ws = wb.active    

    job.total_rows = ws.max_row - 1  # excluding header
    job.processed_rows = 0
    job.save()    
    user = User.objects.get(username=job.created_by)

    try:

        if job.model_type == 'template-master':
            (
                _,
                _,
                success_count,
                failed_count,
                error
            ) = ModelTemplateHandler.process_upload_large_streaming_denormalized(
                job_id,
                job.model_type,
                job.file,
                user.id
            )
        elif job.model_type == 'classification-value':
            (
                _,
                _,
                success_count,
                failed_count,
                error
            ) = ModelTemplateHandler.process_upload_large_streaming_denormalized_classification_value(
                job_id,
                job.model_type,
                job.file,
                user.id
            )  
        elif job.model_type == 'classification-master':
            (
                _,
                _,
                success_count,
                failed_count,
                error
            ) = ModelTemplateHandler.process_upload_large_streaming_denormalized_classification_master(
                job_id,
                job.model_type,
                job.file,
                user.id
            )        
        else:
            (
                _,
                _,
                success_count,
                failed_count,
                error
            ) = ModelTemplateHandler.process_upload_large(
                job_id,
                job.model_type,
                job.file,
                user.id
            )

        job.success_count = success_count
        job.failed_count = failed_count
        job.processed_rows = job.total_rows

        if error:
            job.status = 'failed'
            job.error = error
        else:
            job.status = 'completed'

        job.save()

    except Exception as e:
        job.status = 'failed'
        job.error = str(e)
        job.save()
        raise



@shared_task(bind=True)
def process_download_task(self, job_id,model_type,request_type):
    job = UploadJob.objects.get(job_id=job_id)
    job.status = 'processing'
    job.save()

    job.total_rows =0  # excluding header
    job.processed_rows = 0
    job.save()    
    user = User.objects.get(username=job.created_by)

    try:
        if model_type in ["template-master","classification-master",
            "classification-value"
        ]:

            file_path, filename, error = (
                ModelTemplateHandler
                .generate_denormalized_csv_large(
                    model_type,
                    request_type
                )
            )

            if error:
                raise Exception(error)

        else:

            file_path, filename, error = (
                ModelTemplateHandler
                .generate_csv_large(
                    job.model_type,
                    "data"
                )
            )

            if error:
                raise Exception(error)

        job.file = str(file_path)
        job.status = "completed"
        job.save()

    except Exception as e:

        logger.error(f"CSV generation failed: {str(e)}")
        job.status = "failed"
        job.error = str(e)
        job.save()      