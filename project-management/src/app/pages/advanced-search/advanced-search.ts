import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { NgForm } from '@angular/forms';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { FormBuilder, FormGroup, FormArray } from '@angular/forms';
import { ReactiveFormsModule } from '@angular/forms';
import { saveAs } from 'file-saver';


@Component({
  selector: 'app-advanced-search',
  imports: [SharedModule, ReactiveFormsModule],
  templateUrl: './advanced-search.html',
  styleUrl: './advanced-search.scss',
})
export class AdvancedSearch {

  form!: FormGroup;
  columns: any[] = [];
  totalRecords: number = 0;
  queryPayload: any = null;
  displayColumns: any[] = [];
  pageData: any[] = [];
  rowsize = 10;
  currentPage = 1;
  apiErrorMessage: string = '';
  @ViewChild('dt') table: any;
  showTable:string = '';
  isFuzzySearch = false; // show "Matching (%)" column only for fuzzy searches
  // Data mode toggle: true = Enriched, false = Existing.
  // Default per table matches the data each table showed before the toggle existed.
  isEnriched = false;
  /** UI only. Row spacing of the results table: compact (one line per row) by default, button for comfortable (full text). */
  compactTable = true;
  

  tables = [
    { label: 'Manufacturer Reference Details', value: 'manufacturer_reference' },
    { label: 'Material Enrichment', value: 'item_master' }
  ];

  tableColumns: any = {
    manufacturer_reference: [

      { label: 'HERS Number', value: 'hers_number' },
      { label: 'Material Code', value: 'material_number' },
      { label: 'Manufacturer Part Number', value: 'manufacturer_part_number' },
      { label: 'OEM Part Number', value: 'oem_part_number' },
      { label: 'OEM Model Number', value: 'oem_model_number' },
      { label: 'OEM Serial Number', value: 'oem_serial_number' },
      { label: 'Drawing Number', value: 'drawing_number' },
      { label: 'Position Number', value: 'position_number' },
      { label: 'Tag Number', value: 'tag_number' },
      { label: 'Assembly Number', value: 'assembly_number' },
      { label: 'Manufacturer Number', value: 'manufacturer_code' },
      { label: 'Manufacturer Name', value: 'manufacturer_name' }

    ],
    item_master: [  
      { label: 'Noun', value: 'noun' },
      { label: 'Modifier 1', value: 'modifier1' },
      { label: 'Modifier 2', value: 'modifier2' },
      { label: 'Modifier 3', value: 'modifier3' },
      { label: 'Item Code', value: 'item_code' },
      { label: 'Short Description', value: 'short_desc' },
      { label: 'Basic Text', value: 'basic_text' },
      { label: 'Internal Comments', value: 'internal_comments' },
      { label: 'Inspection Text', value: 'inspection_text' },
      { label: 'PO Text', value: 'po_text' },

      { label: 'UOM', value: 'uom' },
      { label: 'Discipline', value: 'discipline' }
    ]
  };



  operators = [
    { label: '=', value: '=' },
    { label: '>=', value: '>=' },
    { label: '<=', value: '<=' },
    { label: 'Contains', value: 'contains' },
    { label: 'Starts With', value: 'startsWith' },
    { label: 'Ends With', value: 'endsWith' },
    { label: 'Fuzzy Search', value: 'fuzzy' }
  ];

  constructor(private fb: FormBuilder, protected apiService: ApiService,
    protected confirmationService: ConfirmationService,
    protected notify: NotificationService,
    protected errorHandlerService: ErrorHandlerService) { }

  ngOnInit() {
    this.form = this.fb.group({
      table: [null],
      conditions: this.fb.array([])
    });
    this.poulatedefaultColumn();

  }

  poulatedefaultColumn() {
    // Default 4 rows
    for (let i = 0; i < 4; i++) {
      this.addCondition();
    }
  }

  get conditions(): FormArray {
    return this.form.get('conditions') as FormArray;
  }

  addCondition() {
    this.conditions.push(
      this.fb.group({
        column: [null],
        operator: ['='],
        value: ['']
      })
    );
  }

  removeCondition(index: number) {
    this.conditions.removeAt(index);
  }

  onTableChange() {
    this.clearnup();
    const table = this.form.value.table;
    this.columns = this.tableColumns[table] || [];
    // Every search starts on Existing (source) data; Enriched only via the toggle
    this.isEnriched = false;

    // Reset all selected columns when table changes
    this.conditions.controls.forEach(c => c.patchValue({ column: null }));
  }

  resetForm() {
    this.form.reset();
    this.clearnup();
  }

  clearnup() {

    this.columns = [];
    this.conditions.clear();
    this.poulatedefaultColumn();
    this.pageData = [];
    this.totalRecords = 0;
    if (this.table) {
      this.table.first = 0; // reset PrimeNG paginator UI
    }
    this.displayColumns = [];
    this.apiErrorMessage = '';
    this.showTable = '';
    this.isFuzzySearch = false;
    this.isEnriched = false;
  }


  buildQuery() {
    const { table, conditions } = this.form.value;
    this.showTable = table;

    // Filter out conditions without column or value
    const filters = conditions
      .filter((c: any) => c.column && c.value)
      .map((c: any) => {
        // Map operator label to expected backend operator values (optional mapping)
        let operator = c.operator;

        // Normalize operator keys if needed, e.g. 'startsWith' -> 'startswith'
        if (operator === 'startsWith') operator = 'startswith';
        else if (operator === 'endsWith') operator = 'endswith';

        return {
          field: c.column,
          operator: operator,
          value: c.value
        };
      });

    this.isFuzzySearch = filters.some((f: any) => f.operator === 'fuzzy');

    if (!table) {
      console.error('Table must be selected');
      return;
    }

    const queryPayload = {
      table,
      filters,
      data_mode: this.isEnriched ? 'enriched' : 'existing'
    };
    this.queryPayload = queryPayload; // kept for Excel export of the displayed search

    console.log('Built Query Payload:', queryPayload);

    this.apiService.search(queryPayload, this.currentPage, this.rowsize).subscribe({
      next: (res: any) => {
        console.log('Search Result:', res);
        this.pageData = res.results;
        this.totalRecords = res.count; // for paginator
        if (this.pageData.length > 0) {
          this.displayColumns = Object.keys(this.pageData[0]).map(key => ({
            field: key,
            header: this.formatHeader(key)
          }));
          //this.totalRecords = res.count;   // paginator
        }
      },
      error: (err) => {
        this.apiErrorMessage=err.error?.message || 'An error occurred while performing the search.';
        console.error('Search Error:', err);
      }
    });


    return true; // optional return
  }


  formatHeader(key: string): string {
    return key
      .replace(/_/g, ' ')
      .replace(/\b\w/g, c => c.toUpperCase());
  }

  loadLazy(event: any) {
    const page = (event.first / this.rowsize) + 1;
    this.currentPage = page;
    this.buildQuery();
  }

  // Download all results of the displayed search (Item Master / Manufacturer Reference) as Excel
  downloadExcel() {
    if (!this.queryPayload) return;
    const isItem = this.queryPayload.table === 'item_master';
    const request$ = isItem
      ? this.apiService.downloadItemSearchExcel(this.queryPayload)
      : this.apiService.downloadManufacturerSearchExcel(this.queryPayload);
    const fileName = isItem ? 'Item_Master_Search.xlsx' : 'Manufacturer_Reference_Search.xlsx';
    request$.subscribe({
      next: (blob: Blob) => saveAs(blob, fileName),
      error: () => this.apiErrorMessage = 'Failed to download Excel file.'
    });
  }

  // Existing/Enriched toggle changed: re-run the last search (from page 1) if results are shown
  onModeChange() {
    if (this.showTable) {
      this.search();
    }
  }

  search() {
    this.currentPage = 1; // reset to first page on new search
    this.apiErrorMessage = ''; // Clear previous error message
    if (this.table) {
      this.table.first = 0; // reset PrimeNG paginator UI
    }
    this.buildQuery();
  }
}
