import { Component, ViewChild } from '@angular/core';
import { saveAs } from 'file-saver';
import { Subscription } from 'rxjs';
import { TabsModule } from 'primeng/tabs';
import { SharedModule } from '../../shared/shared-module';
import { ApiService } from '../../services/apiservice';
import { KpiCard } from './kpi-card/kpi-card';
import { ReportCharts } from './report-charts/report-charts';

/** Dashboard metadata per report tab: which API fields mean complete / incomplete, and their labels. */
interface ReportTabMeta {
  value: string;
  label: string;
  completeKey: string;
  totalLabel: string;
  completeLabel: string;
  incompleteLabel: string;
  /** Optional extra card: number of groups (the API's `groups` field). */
  groupsLabel?: string;
}

/**
 * Report screen, two independent reports (tabs), each with its own Excel download:
 *  1. Mandatory Field Completion: items whose mandatory attributes (Classification Master
 *     configuration) are not completed; Discipline-wise required vs completed; item details
 *     with their Item Source Values. API: report/, report/export/.
 *  2. Class Attribute Completion: per classification, ALL attributes of the attribute matrix
 *     (mandatory, non-mandatory, Additional Information) required vs filled vs remaining.
 *     API: report/class-completion/, report/class-completion/export/.
 *  3-6. Placeholder Detection, Source Gap Report, Part Number Duplicate, Attribute Duplicate (same structure).
 *
 * Dashboard (header, filter bar, KPI cards, charts) is presentation only: it is computed from the
 * same API responses the tabs already load (summary rows + total row), no extra API calls.
 */
@Component({
  selector: 'app-report',
  imports: [SharedModule, TabsModule, KpiCard, ReportCharts],
  templateUrl: './report.html',
  styleUrl: './report.scss',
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
        this.dataLoaded('mandatory');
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
    if (this.duplicateTabs.some(t => t.value === value)) this.duplicateTab = value as string;
    this.rebuildDashboard();
    if (value === 'value-addition') this.loadValueAddition(true);   // latest counts each time it is opened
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
        this.dataLoaded('class');
      },
      error: (err) => {
        this.classLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Attribute Value Population report.';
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
        this.dataLoaded('placeholder');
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
        this.dataLoaded('source-gap');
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

  // ---------- Tab 5: Part Number Duplicate (same structure as tabs 1-4) ----------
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
        this.dataLoaded('exact-duplicate');
      },
      error: (err) => {
        this.dupLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Part Number Duplicate report.';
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

  // ---------- Tab 6: Attribute Duplicate (same structure as tabs 1-5) ----------
  attrDupSummary: any[] = [];
  attrDupTotal: any = null;
  attrDupPageData: any[] = [];
  attrDupTotalRecords = 0;
  attrDupRowsize = 10;
  attrDupLoading = false;
  attrDupDownloading = false;
  attrDupExpandedRows: { [key: string]: boolean } = {};
  @ViewChild('dtAttrDup') attrDupTable: any;

  loadAttrDupLazy(event: any) {
    const page = (event.first / (event.rows || this.attrDupRowsize)) + 1;
    this.attrDupRowsize = event.rows || this.attrDupRowsize;
    this.loadAttrDupPage(page);
  }

  refreshAttrDup() {
    if (this.attrDupTable) this.attrDupTable.first = 0;
    this.loadAttrDupPage(1, true);
  }

  private loadAttrDupPage(page: number, refresh = false) {
    this.attrDupLoading = true;
    this.apiErrorMessage = '';
    this.apiService.getAttributeDuplicateReport(page, this.attrDupRowsize, refresh).subscribe({
      next: (res: any) => {
        this.attrDupSummary = res.summary;
        this.attrDupTotal = res.total;
        this.attrDupPageData = res.results;
        this.attrDupTotalRecords = res.count;
        this.attrDupExpandedRows = {};
        this.attrDupLoading = false;
        this.dataLoaded('attribute-duplicate');
      },
      error: (err) => {
        this.attrDupLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Attribute Duplicate report.';
      }
    });
  }

  downloadAttrDupExcel() {
    this.attrDupDownloading = true;
    this.apiService.downloadAttributeDuplicateExcel().subscribe({
      next: (blob: Blob) => { this.attrDupDownloading = false; saveAs(blob, 'Attribute_Duplicate_Report.xlsx'); },
      error: () => { this.attrDupDownloading = false; this.apiErrorMessage = 'Failed to download Excel file.'; }
    });
  }

  // ---------- Tab 7: Value Edition (material-wise + attribute-wise tables; Discipline filter is server-side) ----------
  vaSummary: any[] = [];
  vaTotal: any = null;
  vaMaterials: any[] = [];
  vaMaterialCount = 0;
  vaMaterialRows = 10;
  vaLoading = false;
  vaExpandedRows: { [key: string]: boolean } = {};
  vaAttributes: any[] = [];
  vaAttributeCount = 0;
  vaAttributeRows = 10;
  vaAttributesLoading = false;
  vaDownloading = false;
  private vaMaterialsSub?: Subscription;
  private vaAttributesSub?: Subscription;
  @ViewChild('dtVaMaterials') vaMaterialsTable: any;
  @ViewChild('dtVaAttributes') vaAttributesTable: any;

  /** Both tables from page 1: tab opened / Refresh (refresh = rebuild on the server), Discipline changed. */
  loadValueAddition(refresh = false) {
    if (this.vaMaterialsTable) this.vaMaterialsTable.first = 0;
    if (this.vaAttributesTable) this.vaAttributesTable.first = 0;
    this.vaAttributesSub?.unsubscribe();
    this.vaAttributesLoading = true;
    // attributes after materials, so both come from the same (rebuilt) report
    this.loadVaMaterialsPage(1, refresh, () => this.loadVaAttributesPage(1));
  }

  loadVaMaterialsLazy(event: any) {
    this.vaMaterialRows = event.rows || this.vaMaterialRows;
    this.loadVaMaterialsPage(event.first / this.vaMaterialRows + 1);
  }

  loadVaAttributesLazy(event: any) {
    this.vaAttributeRows = event.rows || this.vaAttributeRows;
    this.loadVaAttributesPage(event.first / this.vaAttributeRows + 1);
  }

  private loadVaMaterialsPage(page: number, refresh = false, done?: () => void) {
    this.vaLoading = true;
    this.apiErrorMessage = '';
    this.vaMaterialsSub?.unsubscribe();   // only the latest page / filter counts
    this.vaMaterialsSub = this.apiService.getValueAdditionReport('materials', this.selectedDiscipline, page,
      this.vaMaterialRows, refresh).subscribe({
      next: (res: any) => {
        this.vaSummary = res.summary;
        this.vaTotal = res.total;
        this.vaMaterials = res.results;
        this.vaMaterialCount = res.count;
        this.vaExpandedRows = {};
        this.vaLoading = false;
        this.dataLoaded('value-addition');
        done?.();
      },
      error: (err) => {
        this.vaLoading = false;
        this.vaAttributesLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Value Edition report.';
      }
    });
  }

  private loadVaAttributesPage(page: number) {
    this.vaAttributesLoading = true;
    this.vaAttributesSub?.unsubscribe();
    this.vaAttributesSub = this.apiService.getValueAdditionReport('attributes', this.selectedDiscipline, page,
      this.vaAttributeRows).subscribe({
      next: (res: any) => {
        this.vaAttributes = res.results;
        this.vaAttributeCount = res.count;
        this.vaAttributesLoading = false;
      },
      error: (err) => {
        this.vaAttributesLoading = false;
        this.apiErrorMessage = err.error?.message || err.error?.detail || 'Failed to load the Value Edition report.';
      }
    });
  }

  downloadValueAdditionExcel() {
    this.vaDownloading = true;
    this.apiService.downloadValueAdditionExcel(this.selectedDiscipline).subscribe({
      next: (blob: Blob) => { this.vaDownloading = false; saveAs(blob, 'Value_Edition_Report.xlsx'); },
      error: () => { this.vaDownloading = false; this.apiErrorMessage = 'Failed to download Excel file.'; }
    });
  }

  // ---------- Dashboard (KPI cards, charts, filter bar) ----------
  readonly tabs: ReportTabMeta[] = [
    { value: 'mandatory', label: 'Mandatory Field Completion', completeKey: 'complete_items',
      totalLabel: 'Total Items', completeLabel: 'Complete Items', incompleteLabel: 'Incomplete Items' },
    { value: 'class', label: 'Attribute Value Population', completeKey: 'complete_items',
      totalLabel: 'Total Items', completeLabel: 'Complete Items', incompleteLabel: 'Incomplete Items' },
    { value: 'placeholder', label: 'Placeholder Detection', completeKey: 'clean_items',
      totalLabel: 'Total Items', completeLabel: 'Clean Items', incompleteLabel: 'Items with Placeholders' },
    { value: 'source-gap', label: 'Source Gap Report', completeKey: 'sourced_items',
      totalLabel: 'Enriched Items', completeLabel: 'Items with Source', incompleteLabel: 'Items with Source Gap' },
    { value: 'exact-duplicate', label: 'Part Number Duplicate', completeKey: 'unique_items',
      totalLabel: 'Total Items', completeLabel: 'Unique Items', incompleteLabel: 'Items in Duplicate',
      groupsLabel: 'Items in Duplicate Groups' },
    { value: 'attribute-duplicate', label: 'Attribute Duplicate', completeKey: 'unique_items',
      totalLabel: 'Total Items', completeLabel: 'Unique Items', incompleteLabel: 'Items in Duplicate',
      groupsLabel: 'Items in Duplicate Groups' },
    // own cards (see report.html); these labels are for the charts: new vs corrected attributes
    { value: 'value-addition', label: 'Value Edition', completeKey: 'new_attributes',
      totalLabel: 'Attributes Enriched', completeLabel: 'New Attributes', incompleteLabel: 'Corrected Existing Values' },
  ];

  /** The two report types under the Exact Duplicate heading, and the one last viewed. */
  readonly duplicateTabs = this.tabs.filter(t => t.value === 'exact-duplicate' || t.value === 'attribute-duplicate');
  duplicateTab = 'exact-duplicate';

  selectedDiscipline: string | null = null;
  disciplineOptions: { label: string; value: string }[] = [];
  /** Summary rows shown in each tab's summary table (Discipline filter applied). */
  shownSummary: { [tab: string]: any[] } = {};
  /** Browser time each report's data was last received. */
  loadedAt: { [tab: string]: Date } = {};
  kpi = { total: null as number | null, complete: null as number | null, incomplete: null as number | null, groups: null as number | null,
    totalPercent: null as number | null, completePercent: null as number | null, incompletePercent: null as number | null };
  chartRows: any[] = [];
  chartTotal: any = null;
  /** Value Edition cards: the Total row, or the selected discipline's row. */
  vaRow: any = null;
  vaPercent = { attributes: null as number | null, materials: null as number | null };

  get activeMeta(): ReportTabMeta {
    return this.tabs.find(t => t.value === (this.activeTab ?? 'mandatory')) || this.tabs[0];
  }

  /** Existing per-tab state, looked up by tab value (no data is copied). */
  private tabState(tab: string) {
    switch (tab) {
      case 'class': return { summary: this.classSummary, total: this.classTotal, loading: this.classLoading,
        downloading: this.classDownloading, totalRecords: this.classTotalRecords };
      case 'placeholder': return { summary: this.phSummary, total: this.phTotal, loading: this.phLoading,
        downloading: this.phDownloading, totalRecords: this.phTotalRecords };
      case 'source-gap': return { summary: this.sgSummary, total: this.sgTotal, loading: this.sgLoading,
        downloading: this.sgDownloading, totalRecords: this.sgTotalRecords };
      case 'exact-duplicate': return { summary: this.dupSummary, total: this.dupTotal, loading: this.dupLoading,
        downloading: this.dupDownloading, totalRecords: this.dupTotalRecords };
      case 'attribute-duplicate': return { summary: this.attrDupSummary, total: this.attrDupTotal, loading: this.attrDupLoading,
        downloading: this.attrDupDownloading, totalRecords: this.attrDupTotalRecords };
      case 'value-addition': return { summary: this.vaSummary, total: this.vaTotal, loading: this.vaLoading,
        downloading: this.vaDownloading, totalRecords: this.vaMaterialCount };
      default: return { summary: this.summary, total: this.total, loading: this.loading,
        downloading: this.downloading, totalRecords: this.totalRecords };
    }
  }

  get activeState() { return this.tabState(this.activeMeta.value); }

  private dataLoaded(tab: string) {
    this.loadedAt[tab] = new Date();
    this.rebuildDashboard();
  }

  /** Recompute KPI cards, charts and filtered summary tables; runs only when data, tab or filter changes. */
  rebuildDashboard() {
    const meta = this.activeMeta;
    const state = this.tabState(meta.value);
    const summary: any[] = state.summary || [];

    this.disciplineOptions = summary.map(s => ({ label: s.discipline || '-', value: s.discipline }));
    const notLoaded = meta.value === 'value-addition' && !summary.length;   // keep the filter while it loads
    if (!notLoaded && this.selectedDiscipline !== null && !summary.some(s => s.discipline === this.selectedDiscipline)) {
      this.selectedDiscipline = null;   // discipline not present in this report
    }
    for (const t of this.tabs) {
      const rows: any[] = this.tabState(t.value).summary || [];
      this.shownSummary[t.value] = this.selectedDiscipline === null
        ? rows : rows.filter(r => r.discipline === this.selectedDiscipline);
    }

    const row = this.selectedDiscipline === null
      ? state.total : summary.find(s => s.discipline === this.selectedDiscipline) || null;
    this.chartRows = this.shownSummary[meta.value];
    this.chartTotal = row;
    this.vaRow = row;
    if (meta.value === 'value-addition') {   // charts: new vs corrected attributes, in the fields they read
      const chart = (r: any) => r && { ...r, total_items: r.attributes_enriched, items: r.corrected_attributes };
      this.chartRows = this.chartRows.map(chart);
      this.chartTotal = chart(row);
    }
    const total = row ? row.total_items ?? 0 : null;
    const complete = row ? row[meta.completeKey] ?? 0 : null;
    const incomplete = row ? row.items ?? 0 : null;
    const percentOf = (part: number | null, whole: number | null | undefined) =>
      part !== null && whole ? part * 100 / whole : null;
    this.vaPercent = {
      attributes: percentOf(row?.attributes_enriched ?? null, row?.attributes_total),
      materials: percentOf(row?.materials_enriched ?? null, row?.total_items),
    };
    this.kpi = {
      total,
      complete,
      incomplete,
      groups: row ? row.groups ?? 0 : null,
      // Total: share of the report's overall total (100% unless a discipline is selected); others: share of Total
      totalPercent: percentOf(total, state.total?.total_items),
      completePercent: percentOf(complete, total),
      incompletePercent: percentOf(incomplete, total),
    };
  }

  onDisciplineChange() {
    this.rebuildDashboard();
    if (this.activeTab === 'value-addition') this.loadValueAddition();
  }

  /** Refresh: the active tab's existing refresh (rebuilds the report on the server). */
  generateReport() {
    switch (this.activeMeta.value) {
      case 'class': return this.refreshClass();
      case 'placeholder': return this.refreshPh();
      case 'source-gap': return this.refreshSg();
      case 'exact-duplicate': return this.refreshDup();
      case 'attribute-duplicate': return this.refreshAttrDup();
      case 'value-addition': return this.loadValueAddition(true);
      default: return this.refresh();
    }
  }

  /** Download Excel: the active tab's existing export. */
  downloadActiveExcel() {
    switch (this.activeMeta.value) {
      case 'class': return this.downloadClassExcel();
      case 'placeholder': return this.downloadPhExcel();
      case 'source-gap': return this.downloadSgExcel();
      case 'exact-duplicate': return this.downloadDupExcel();
      case 'attribute-duplicate': return this.downloadAttrDupExcel();
      case 'value-addition': return this.downloadValueAdditionExcel();
      default: return this.downloadExcel();
    }
  }
}
