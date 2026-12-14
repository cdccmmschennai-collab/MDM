import { Component, EventEmitter, Input, Output, viewChild } from '@angular/core';
import { SharedModule } from '../shared-module';
import { MessageService } from 'primeng/api';
import { ApiService } from '../../services/apiservice';
import * as FileSaver from 'file-saver';
import { environment } from '../../../environments/environment';
import { HttpClient, HttpEventType, HttpResponse } from '@angular/common/http';
import { FileUpload } from 'primeng/fileupload';
import { Router } from '@angular/router';
import { PermissionService } from '../../services/permission.service';

@Component({
  selector: 'import-excel',
  imports: [SharedModule],
  templateUrl: './import-excel.html',
  styleUrl: './import-excel.scss',
})
export class ImportExcel {

  @Input() dialogHeader: string = 'Import Excel File';
  @Input() fileFormatColumns: string = 'UoM Code, UoM Description';
  @Input() templateUrl: string = 'assets/templates/UoM_Template.xlsx';
  @Input() buttonLabel: string = 'Import from Excel';
  @Input() buttonIcon: string = 'pi pi-upload';
  @Input() isDisabled: boolean = true;
  @Input() modelType: string = 'uom';
  /**
   * Look of the upload popup only. 'default' = the existing design (all screens outside Master 1);
   * 'attachment' = the Material Enrichment Update attachment design (Master 1 screens).
   * Both use the same file checks, upload, progress and summary logic below.
   */
  @Input() variant: 'default' | 'attachment' = 'default';

  @Output() fileUploaded = new EventEmitter<any>();


  displayDialog: boolean = false;
  selectedFile: File | null = null;
  private baseUrl = environment.apiUrl
  jobId: string = '';
  status: string = '';

  excelBlob: any = null;
  displaySummaryDialog: boolean = false;

  successCount = 0;
  failedCount = 0;
  processedRows: number = 0;
  totalRows: number = 0;
  downloadFileName: string = '';
  isDownloading = false;
  failedMessssages:any;
  displayDownloadSummaryDialog: boolean = false;
  showDownloadbtn: boolean = false;
  downloadMessage: string = '';
  jobsDetails: any;

  constructor(private messageService: MessageService,
    private apiService: ApiService,
    private http: HttpClient,
    private permissions: PermissionService,
    private router: Router) { 
      this.displayDownloadSummaryDialog = false;
    }

  openDialog() {
    this.displayDialog = true;
  }

  onFileUpload(event: any) {
    const file = event.files[0];
    this.fileUploaded.emit(file);

    this.messageService.add({ severity: 'success', summary: 'Success', detail: 'File uploaded successfully' });
    this.displayDialog = false;
  }

  onDownloadTemplate() {
    this.downloadExcel("template");
  }

  onDownloadData() {
    // Full data download is an Export action (also enforced by the API)
    if (!this.permissions.can(PermissionService.routeOf(this.router.url), 'export')) {
      this.messageService.add({ severity: 'warn', summary: 'Not allowed', detail: 'Your role cannot export this screen.' });
      return;
    }
    //this.downloadExcel("data");
    this.downloadLargeData("data");
  }

  onFileSelect(event: any) {
    if (event.files && event.files.length > 0) {
      this.selectedFile = event.files[0];
    }
  }

  onFileRemove(event: any) {
    this.selectedFile = null;
  }

  resetFile(fileUploader: any) {
    fileUploader.clear();
    this.selectedFile = null;
  }

  uploadFile() {
    if (!this.selectedFile) {
      alert('Please select a file first.');
      return;
    }

    const now = new Date();

    const formattedDate =
      now.getFullYear().toString() +
      String(now.getMonth() + 1).padStart(2, '0') +
      String(now.getDate()).padStart(2, '0') +
      String(now.getHours()).padStart(2, '0') +
      String(now.getMinutes()).padStart(2, '0') +
      String(now.getSeconds()).padStart(2, '0') +
      String(now.getMilliseconds()).padStart(3, '0');  // milliseconds

    const originalName = this.selectedFile.name;
    const extension = originalName.substring(originalName.lastIndexOf('.'));

    const newFileName = `${formattedDate}${extension}`;

    const renamedFile = new File(
      [this.selectedFile],
      newFileName,
      { type: this.selectedFile.type }
    );


    const formData = new FormData();
    formData.append('file', renamedFile);
    formData.append('model', this.modelType);
    this.failedMessssages = '';

    this.http.post(`${this.baseUrl}uploadtemplate/`, formData).subscribe({
      next: (event: any) => {
        this.jobId = event.job_id;
        this.status = event.status;      
        this.reset();  
        this.displaySummaryDialog = true;
        this.pollStatus();
      },
      error: (err) => {
        console.error('Upload failed', err);
        alert('Upload failed!');
      }
    });
  }

  downloadDetailsReport() {
    this.isDownloading = true;

    this.http.get(`${this.baseUrl}downloadDetailsReport/${this.jobId}/`, {
      responseType: 'blob',
      observe: 'response'
    }).subscribe({
      next: (response: HttpResponse<Blob>) => {
        const blob = response.body!;
        const contentDisposition = response.headers.get('content-disposition');

        let filename = 'Details_Report.xlsx';
        if (contentDisposition) {
          const match = contentDisposition.match(/filename="?(.+)"?/);
          if (match && match[1]) {
            filename = match[1];
          }
        }
        if(this.jobsDetails && this.jobsDetails.report_file=="download"){
          filename = this.modelType + '_data.csv';
        }

        this.triggerDownload(blob, filename);
        this.isDownloading = false;
        this.showDownloadbtn = false;
      },
      error: () => {
        alert('Download failed');
        this.isDownloading = false;
      }
    });
  }

  downloadExcel(type: 'template' | 'data', data?: any) {

    const payload: any = { type, model: this.modelType };

    this.http.post(`${this.baseUrl}downloadtemplate/`, payload, { responseType: 'blob' })
      .subscribe((blob: Blob) => {
        // Create a link to download
        const url = window.URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = this.getFileName(type);
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        window.URL.revokeObjectURL(url);
      }, error => {
        console.error('Download failed', error);
      });
  }

  getFileName(type: 'template' | 'data'): string {

    return type === 'template' ? this.modelType + '_Template.xlsx' : this.modelType + '_FullData.xlsx';
  }

  pollStatus(isDownload: boolean = false) {
    if (!this.jobId) return;

    const interval = setInterval(() => {
      this.http.get<any>(`${this.baseUrl}job-status/${this.jobId}/`)
        .subscribe(res => {
          this.status = res.status;
          this.processedRows = res.processed_rows;
          this.totalRows = res.total_rows;
          this.successCount = res.success;
          this.failedCount = res.failed; 
          this.jobsDetails = res;         

          if (res.status === 'completed' || res.status === 'failed') {
            if(!isDownload){
              this.fileUploaded.emit(this.selectedFile);
            }
            this.selectedFile = null;
            this.displayDialog = false;
            if(res.status === 'failed'){
              this.failedMessssages = res.error;
            }
            this.downloadMessage = 'Your required file is complete and ready for download';
            this.showDownloadbtn=true;
            clearInterval(interval);
          }
        });
    }, 3000);
  }
  

  private triggerDownload(blob: Blob, filename: string) {
    const url = window.URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    window.URL.revokeObjectURL(url);
  }

  //reset
  reset() {        
    this.status = '';
    this.successCount = 0;
    this.failedCount = 0;
    this.processedRows = 0;
    this.totalRows = 0;    
  }

  downloadLargeData(type: 'template' | 'data', data?: any) {
      const payload: any = { type, model: this.modelType };

      this.http.post(`${this.baseUrl}start-download/`, payload).subscribe({
      next: (event: any) => {
        this.jobId = event.job_id;
        this.status = event.status;      
        this.reset();  
        this.displayDownloadSummaryDialog = true;
        this.downloadMessage = 'Your required file is in progress';
        this.pollStatus(true);
      },
      error: (err) => {
        console.error('Upload failed', err);
        alert('Upload failed!');
      }
    });
  }

  


}
