import { Component, ViewChild } from '@angular/core';
import { saveAs } from 'file-saver';
import { TabsModule } from 'primeng/tabs';
import { SharedModule } from '../../shared/shared-module';
import { ApiService } from '../../services/apiservice';

/**
 * Report screen, two independent reports (tabs), each with its own Excel download:
 *  1. Mandatory Field Completion: items whose mandatory attributes (Classification Master
 *     configuration) are not completed; Discipline-wise required vs completed; item details
 *     with their Item Source Values. API: report/, report/export/.
 *  2. Class Attribute Completion: per classification, ALL attributes of the attribute matrix
 *     (mandatory, non-mandatory, Additional Information) required vs filled vs remaining.
 *     API: report/class-completion/, report/class-completion/export/.
 */
@Component({
  selector: 'app-report',
  imports: [SharedModule, TabsModule],
  templateUrl: './report.html',
  styleUrl: '../advanced-search/advanced-search.scss',
})
export class Report {

  summary: any[] = [];
  total: any = null;
  pageData: any[] = [];
  totalRecords = 0;
  rowsize = 10;
  loading = false;
  downloading = false;
  apiErrorMessage = '';
  expandedRows: { [key: string]: boolean } = {};
  @ViewChild('dt') table: any;

  constructor(protected apiService: ApiService) { }

  // Lazy table: first load and every page change
  loadLazy(event: any) {
    const page = (event.first / (event.rows || this.rowsize)) + 1;
    this.rowsize = event.rows || this.rowsize;
    this.loadPage(page);
  }

  refresh() {
    if (this.table) this.table.first = 0;
    this.loadPage(1, true);
  }

  private loadPage(page: number, refresh = false) {
    this.loading = true;
    this.apiErrorMessage = '';
    this.apiService.getReport(page, this.rowsize, refresh).subscribe({
      next: (res: any) => {
        this.summary = res.summary;
        this.total = res.total;
        this.pageData = res.results;
        this.totalRecords = res.count;
        this.expandedRows = {};
        this.loading = false;
      },
      error: (err) => {
        this.loading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the report.';
      }
    });
  }

  downloadExcel() {
    this.downloading = true;
    this.apiService.downloadReportExcel().subscribe({
      next: (blob: Blob) => { this.downloading = false; saveAs(blob, 'Mandatory_Field_Report.xlsx'); },
      error: () => { this.downloading = false; this.apiErrorMessage = 'Failed to download Excel file.'; }
    });
  }

  // ---------- Tab 2: Class Attribute Completion (same structure as tab 1) ----------
  activeTab: string | number | undefined = 'mandatory';
  classSummary: any[] = [];
  classTotal: any = null;
  classPageData: any[] = [];
  classTotalRecords = 0;
  classRowsize = 10;
  classLoading = false;
  classDownloading = false;
  classExpandedRows: { [key: string]: boolean } = {};
  @ViewChild('dtClass') classTable: any;

  onTabChange(value: string | number | undefined) {
    this.activeTab = value;
  }

  // Lazy table: first load (when the tab's table is first shown) and every page change
  loadClassLazy(event: any) {
    const page = (event.first / (event.rows || this.classRowsize)) + 1;
    this.classRowsize = event.rows || this.classRowsize;
    this.loadClassPage(page);
  }

  refreshClass() {
    if (this.classTable) this.classTable.first = 0;
    this.loadClassPage(1, true);
  }

  private loadClassPage(page: number, refresh = false) {
    this.classLoading = true;
    this.apiErrorMessage = '';
    this.apiService.getClassCompletion(page, this.classRowsize, refresh).subscribe({
      next: (res: any) => {
        this.classSummary = res.summary;
        this.classTotal = res.total;
        this.classPageData = res.results;
        this.classTotalRecords = res.count;
        this.classExpandedRows = {};
        this.classLoading = false;
      },
      error: (err) => {
        this.classLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Class Attribute Completion report.';
      }
    });
  }

  downloadClassExcel() {
    this.classDownloading = true;
    this.apiService.downloadClassCompletionExcel().subscribe({
      next: (blob: Blob) => { this.classDownloading = false; saveAs(blob, 'Class_Attribute_Completion.xlsx'); },
      error: () => { this.classDownloading = false; this.apiErrorMessage = 'Failed to download Excel file.'; }
    });
  }

  // ---------- Tab 3: Placeholder Detection (same structure as tabs 1 and 2) ----------
  phSummary: any[] = [];
  phTotal: any = null;
  phPageData: any[] = [];
  phTotalRecords = 0;
  phRowsize = 10;
  phLoading = false;
  phDownloading = false;
  phExpandedRows: { [key: string]: boolean } = {};
  @ViewChild('dtPh') phTable: any;

  loadPhLazy(event: any) {
    const page = (event.first / (event.rows || this.phRowsize)) + 1;
    this.phRowsize = event.rows || this.phRowsize;
    this.loadPhPage(page);
  }

  refreshPh() {
    if (this.phTable) this.phTable.first = 0;
    this.loadPhPage(1, true);
  }

  private loadPhPage(page: number, refresh = false) {
    this.phLoading = true;
    this.apiErrorMessage = '';
    this.apiService.getPlaceholderReport(page, this.phRowsize, refresh).subscribe({
      next: (res: any) => {
        this.phSummary = res.summary;
        this.phTotal = res.total;
        this.phPageData = res.results;
        this.phTotalRecords = res.count;
        this.phExpandedRows = {};
        this.phLoading = false;
      },
      error: (err) => {
        this.phLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Placeholder Detection report.';
      }
    });
  }

  downloadPhExcel() {
    this.phDownloading = true;
    this.apiService.downloadPlaceholderExcel().subscribe({
      next: (blob: Blob) => { this.phDownloading = false; saveAs(blob, 'Placeholder_Detection.xlsx'); },
      error: () => { this.phDownloading = false; this.apiErrorMessage = 'Failed to download Excel file.'; }
    });
  }

  // ---------- Tab 4: Source Gap Report (same structure as tabs 1-3) ----------
  sgSummary: any[] = [];
  sgTotal: any = null;
  sgPageData: any[] = [];
  sgTotalRecords = 0;
  sgRowsize = 10;
  sgLoading = false;
  sgDownloading = false;
  sgExpandedRows: { [key: string]: boolean } = {};
  @ViewChild('dtSg') sgTable: any;

  loadSgLazy(event: any) {
    const page = (event.first / (event.rows || this.sgRowsize)) + 1;
    this.sgRowsize = event.rows || this.sgRowsize;
    this.loadSgPage(page);
  }

  refreshSg() {
    if (this.sgTable) this.sgTable.first = 0;
    this.loadSgPage(1, true);
  }

  private loadSgPage(page: number, refresh = false) {
    this.sgLoading = true;
    this.apiErrorMessage = '';
    this.apiService.getSourceGapReport(page, this.sgRowsize, refresh).subscribe({
      next: (res: any) => {
        this.sgSummary = res.summary;
        this.sgTotal = res.total;
        this.sgPageData = res.results;
        this.sgTotalRecords = res.count;
        this.sgExpandedRows = {};
        this.sgLoading = false;
      },
      error: (err) => {
        this.sgLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Source Gap Report.';
      }
    });
  }

  downloadSgExcel() {
    this.sgDownloading = true;
    this.apiService.downloadSourceGapExcel().subscribe({
      next: (blob: Blob) => { this.sgDownloading = false; saveAs(blob, 'Source_Gap_Report.xlsx'); },
      error: () => { this.sgDownloading = false; this.apiErrorMessage = 'Failed to download Excel file.'; }
    });
  }

  // ---------- Tab 5: Exact Duplicate (same structure as tabs 1-4) ----------
  dupSummary: any[] = [];
  dupTotal: any = null;
  dupPageData: any[] = [];
  dupTotalRecords = 0;
  dupRowsize = 10;
  dupLoading = false;
  dupDownloading = false;
  dupExpandedRows: { [key: string]: boolean } = {};
  @ViewChild('dtDup') dupTable: any;

  loadDupLazy(event: any) {
    const page = (event.first / (event.rows || this.dupRowsize)) + 1;
    this.dupRowsize = event.rows || this.dupRowsize;
    this.loadDupPage(page);
  }

  refreshDup() {
    if (this.dupTable) this.dupTable.first = 0;
    this.loadDupPage(1, true);
  }

  private loadDupPage(page: number, refresh = false) {
    this.dupLoading = true;
    this.apiErrorMessage = '';
    this.apiService.getExactDuplicateReport(page, this.dupRowsize, refresh).subscribe({
      next: (res: any) => {
        this.dupSummary = res.summary;
        this.dupTotal = res.total;
        this.dupPageData = res.results;
        this.dupTotalRecords = res.count;
        this.dupExpandedRows = {};
        this.dupLoading = false;
      },
      error: (err) => {
        this.dupLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Exact Duplicate report.';
      }
    });
  }

  downloadDupExcel() {
    this.dupDownloading = true;
    this.apiService.downloadExactDuplicateExcel().subscribe({
      next: (blob: Blob) => { this.dupDownloading = false; saveAs(blob, 'Exact_Duplicate_Report.xlsx'); },
      error: () => { this.dupDownloading = false; this.apiErrorMessage = 'Failed to download Excel file.'; }
    });
  }
}
