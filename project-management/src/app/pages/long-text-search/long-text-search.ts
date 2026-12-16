import { Component, ViewChild } from '@angular/core';
import { FormArray, FormBuilder, FormGroup, ReactiveFormsModule } from '@angular/forms';
import { saveAs } from 'file-saver';
import { SharedModule } from '../../shared/shared-module';
import { ApiService } from '../../services/apiservice';

/**
 * Long Text Search: search items by PO Text (and Material Code / Short Description),
 * show the full PO Text, Existing/Enriched toggle and Excel download.
 * Same flow as Advanced Search (Item Master table), on its own screen and API.
 */
@Component({
  selector: 'app-long-text-search',
  imports: [SharedModule, ReactiveFormsModule],
  templateUrl: './long-text-search.html',
  styleUrl: '../advanced-search/advanced-search.scss',
})
export class LongTextSearch {

  form!: FormGroup;
  pageData: any[] = [];
  totalRecords = 0;
  rowsize = 10;
  currentPage = 1;
  queryPayload: any = null;
  apiErrorMessage = '';
  searched = false;
  // Data mode toggle: false = Existing (source data, the default), true = Enriched (Item Master)
  isEnriched = false;
  /** UI only. Row spacing of the results table: compact (one line per row) by default, button for comfortable (full text). */
  compactTable = true;
  @ViewChild('dt') table: any;

  columns = [
    { label: 'PO Text', value: 'po_text' },
    { label: 'Material Code', value: 'item_code' },
    { label: 'Short Description', value: 'short_desc' },
  ];

  // No Fuzzy Search: Postgres levenshtein() is limited to 255 chars and PO Text is up to 4000
  operators = [
    { label: 'Contains', value: 'contains' },
    { label: '=', value: '=' },
    { label: 'Starts With', value: 'startswith' },
    { label: 'Ends With', value: 'endswith' },
  ];

  constructor(private fb: FormBuilder, protected apiService: ApiService) { }

  ngOnInit() {
    this.form = this.fb.group({ conditions: this.fb.array([]) });
    this.addCondition('po_text');
  }

  get conditions(): FormArray {
    return this.form.get('conditions') as FormArray;
  }

  addCondition(column: string | null = null) {
    this.conditions.push(this.fb.group({ column: [column], operator: ['contains'], value: [''] }));
  }

  removeCondition(index: number) {
    this.conditions.removeAt(index);
  }

  resetForm() {
    this.conditions.clear();
    this.addCondition('po_text');
    this.pageData = [];
    this.totalRecords = 0;
    this.queryPayload = null;
    this.apiErrorMessage = '';
    this.searched = false;
    this.isEnriched = false;
    if (this.table) this.table.first = 0;
  }

  search() {
    this.currentPage = 1;
    this.apiErrorMessage = '';
    if (this.table) this.table.first = 0; // reset PrimeNG paginator UI
    this.loadPage();
  }

  loadLazy(event: any) {
    if (!this.searched) return; // table's initial lazy load: wait for the user's first Search
    this.currentPage = (event.first / this.rowsize) + 1;
    this.loadPage();
  }

  // Existing/Enriched toggle changed: re-run the last search from page 1 if results are shown
  onModeChange() {
    if (this.searched) this.search();
  }

  private loadPage() {
    const filters = this.form.value.conditions
      .filter((c: any) => c.column && c.value)
      .map((c: any) => ({ field: c.column, operator: c.operator, value: c.value }));
    this.queryPayload = { filters, data_mode: this.isEnriched ? 'enriched' : 'existing' };
    this.searched = true;

    this.apiService.longTextSearch(this.queryPayload, this.currentPage, this.rowsize).subscribe({
      next: (res: any) => {
        this.pageData = res.results;
        this.totalRecords = res.count;
      },
      error: (err) => {
        this.apiErrorMessage = err.error?.message || 'An error occurred while performing the search.';
      }
    });
  }

  // Download all results of the displayed search as Excel
  downloadExcel() {
    if (!this.queryPayload) return;
    this.apiService.downloadLongTextSearchExcel(this.queryPayload).subscribe({
      next: (blob: Blob) => saveAs(blob, 'Long_Text_Search.xlsx'),
      error: () => this.apiErrorMessage = 'Failed to download Excel file.'
    });
  }
}
