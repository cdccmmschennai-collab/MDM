import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { Noun } from '../noun/noun';
import { value } from '@primeuix/themes/aura/knob';
import { HttpParams } from '@angular/common/http';
import { FormBuilder, FormGroup, FormArray, FormControl, ReactiveFormsModule, NgForm } from '@angular/forms';
import { Table } from 'primeng/table';
import { saveAs } from 'file-saver';


@Component({
  selector: 'app-item-advanced-search',
  imports: [SharedModule, ReactiveFormsModule],
  templateUrl: './item-advanced-search.html',
  styleUrl: './item-advanced-search.scss',
})
export class ItemAdvancedSearch extends BaseCrudComponent<TemplateMasterModel> {

  searchForm!: FormGroup;
  conditionColumns: any[] = [];
  // Data mode toggle: false = Existing (source data, the default), true = Enriched (Item Master)
  isEnriched = false;
  /** UI only. Row spacing of the results table: compact (one line per row) by default, button for comfortable (full text). */
  compactTable = true;
  conditionOperators = [
    { label: '=', value: '=' },
    // { label: '>=', value: '>=' },
    // { label: '<=', value: '<=' },
    // { label: 'Contains', value: 'contains' },
    // { label: 'Starts With', value: 'startsWith' },
    // { label: 'Ends With', value: 'endsWith' }
  ];
  conditionValues: Map<number, any[]> = new Map();
  conditionSuggestions: Map<number, any[]> = new Map();
  conditionLoading: Map<number, boolean> = new Map();
  conditionSearchTimeout: any;

  // Search results table
  searchResults: any[] = [];
  searchLoading: boolean = false;
  searchTotalRecords: number = 0;
  searchPage: number = 1;
  searchPageSize: number = 10;
  hasSearched: boolean = false;
  lastSearchPayload: any = null; // payload of the results currently shown, reused by the Excel download

  @ViewChild('searchResultsTable') searchResultsTable!: Table;

 endpoint = 'classification-master';
  formData: TemplateMasterModel = { template_id: 0, noun: null!, modifier1: null, modifier2: null, modifier3: null, attributes: [] };
  attributeForm: TemplateAttributeModel[] = [{ template: 0, attribute: 0, attributeName: '', value:0,valueName: '', sequence_number: 1, mandatory: false, shortdescind: false, header: false, classid: null, abbreviation: null }];
  nounList: NounMaster[] = [];
  modifierList1: ModifierMaster[] = []
  modifierList2: ModifierMaster[] = []
  modifierList3: ModifierMaster[] = []
  attributeList: AttributeMaster[] = [];
  selectedAttributes!: AttributeMaster;
  attributeMaterList: AttributeMaster[] = [];
  modiferNoneString = '--';
  templatecode: string = '';
  

  constructor(apiService: ApiService,
    confirmationService: ConfirmationService,
    notify: NotificationService,
    errorHandlerService: ErrorHandlerService,
    private fb: FormBuilder
  ) {
    super(apiService, confirmationService, notify, errorHandlerService);
  }

  override ngOnInit(): void {
    this.searchForm = this.fb.group({
      conditions: this.fb.array([])
    });
    this.populateDefaultConditions();
    this.loadNoun();
  }

  get conditions(): FormArray {
    return this.searchForm.get('conditions') as FormArray;
  }

  getConditionValues(index: number): any[] {
    return this.conditionValues.get(index) || [];
  }

  getConditionSuggestions(index: number): any[] {
    return this.conditionSuggestions.get(index) || [];
  }

  isLoadingValues(index: number): boolean {
    return this.conditionLoading.get(index) || false;
  }

  getValueControl(index: number): FormControl {
    return this.conditions.at(index).get('value') as FormControl;
  }

  getAbbreviation(index: number): string {
    return this.conditions.at(index).get('value')?.value?.abbreviation || '';
  }

  loadConditionValues(index: number, columnValue: string): void {
    if (!this.templatecode || !columnValue) {
      this.conditionValues.set(index, []);
      this.conditionSuggestions.set(index, []);
      this.apiErrorMessage = null;
      return;
    }

    this.apiErrorMessage = null;
    this.conditionLoading.set(index, true);
    this.conditionValues.set(index, []);
    this.conditionSuggestions.set(index, []);

    this.apiService.getDropdown('im-attribute-values', '', {
      template_id: parseInt(this.templatecode, 10),
      attribute_id: parseInt(columnValue, 10),
      data_mode: this.isEnriched ? 'enriched' : 'existing'
    }).subscribe({
      next: (data) => {
        this.conditionValues.set(index, data);
        this.conditionSuggestions.set(index, data);
        this.conditionLoading.set(index, false);

        if (!data || data.length === 0) {
          this.apiErrorMessage = 'No data found for the selected attribute.';
        }
      },
      error: () => {
        this.conditionValues.set(index, []);
        this.conditionLoading.set(index, false);
      }
    });
  }

  searchConditionValues(event: any, index: number): void {
    clearTimeout(this.conditionSearchTimeout);
    this.conditionSearchTimeout = setTimeout(() => {
      const query = (event.query || '').toLowerCase();
      const allValues = this.conditionValues.get(index) || [];
      if (!query) {
        this.conditionSuggestions.set(index, allValues);
      } else {
        this.conditionSuggestions.set(index,
          allValues.filter((v: any) =>
            v.description.toLowerCase().includes(query) ||
            v.abbreviation.toLowerCase().includes(query)
          )
        );
      }
    }, 150);
  }

  onColumnChange(index: number, columnValue: string): void {
    this.loadConditionValues(index, columnValue);
  }

  onDropdownClick(index: number): void {
    const allValues = this.conditionValues.get(index) || [];
    this.conditionSuggestions.set(index, [...allValues]);
  }

  addCondition(): void {
    const newIndex = this.conditions.length;
    this.conditions.push(
      this.fb.group({
        column: [null],
        operator: ['='],
        value: [''],
        abbreviation: ['']
      })
    );
    this.conditionValues.set(newIndex, []);
    this.conditionSuggestions.set(newIndex, []);
    this.conditionLoading.set(newIndex, false);

    // Listen for column changes to load values
    const columnControl = this.conditions.at(newIndex).get('column');
    if (columnControl) {
      columnControl.valueChanges.subscribe((value: string) => {
        if (value) {
          this.onColumnChange(newIndex, value);
        }
      });
    }

    // Listen for value changes to set abbreviation
    const valueControl = this.conditions.at(newIndex).get('value');
    const abbrControl = this.conditions.at(newIndex).get('abbreviation');
    if (valueControl && abbrControl) {
      valueControl.valueChanges.subscribe((val: any) => {
        if (typeof val === 'number') {
          // For single select, val is id
          const allValues = this.conditionValues.get(newIndex) || [];
          const selectedItem = allValues.find(item => item.id === val);
          if (selectedItem) {
            abbrControl.setValue(selectedItem.abbreviation);
          }
        } else if (typeof val === 'string') {
          // For text input
          abbrControl.setValue(val);
        }
      });
    }
  }

  removeCondition(index: number): void {
    this.conditions.removeAt(index);
  }

  resetSearchForm(): void {
    this.conditions.clear();
    this.addCondition();
    this.searchResults = [];
    this.searchTotalRecords = 0;
    this.hasSearched = false;
    this.apiErrorMessage = null;
  }

  clearSearchResults(): void {
    this.searchResults = [];
    this.searchTotalRecords = 0;
    this.searchPage = 1;
  }

  viewSearchResult(item: any): void {
    // Navigate to item master view/edit
    console.log('View item:', item);
    // TODO: Implement navigation to item master page with item data
  }

  searchConditions(): void {
    const { conditions } = this.searchForm.value;
    const filters = conditions
      .filter((c: any) => c.column && (c.value || c.abbreviation))
      .map((c: any) => {
        let operator = c.operator;
        if (operator === 'startsWith') operator = 'startswith';
        else if (operator === 'endsWith') operator = 'endswith';
        // Handle value: id (single select) or string (text input), or use abbreviation
        const value = c.value || c.abbreviation;
        const filter: any = { field: c.column, operator, value };
        if (typeof value === 'string') filter.match = 'text'; // typed value, not a picked id
        return filter;
      });

    // Build payload with filters and template context
    const payload: any = { filters, data_mode: this.isEnriched ? 'enriched' : 'existing' };

    if (this.formData.noun) {
      payload.noun = this.formData.noun;
    }
    if (this.formData.modifier1 && this.formData.modifier1 !== 0) {
      payload.modifier1 = this.formData.modifier1;
    }
    if (this.formData.modifier2 && this.formData.modifier2 !== 0) {
      payload.modifier2 = this.formData.modifier2;
    }
    if (this.formData.modifier3 && this.formData.modifier3 !== 0) {
      payload.modifier3 = this.formData.modifier3;
    }
    if (this.templatecode) {
      payload.template_id = parseInt(this.templatecode, 10);
    }

    // Ensure valid page number
    const page = isNaN(this.searchPage) ? 1 : this.searchPage;
    const pageSize = isNaN(this.searchPageSize) ? 10 : this.searchPageSize;

    this.searchLoading = true;
    this.apiService.itemAdvancedSearch(payload, page, pageSize).subscribe({
      next: (response: any) => {
        this.searchResults = response.results || [];
        this.searchTotalRecords = response.count || 0;
        this.searchLoading = false;
        this.hasSearched = true;
        this.lastSearchPayload = payload;
      },
      error: (err) => {
        this.searchLoading = false;
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Search Failed'
        );
      }
    });
  }

  // Download all results of the displayed search (every page, not just the current one) as Excel
  downloadExcel(): void {
    if (!this.lastSearchPayload) return;
    this.apiService.downloadItemAdvancedSearchExcel(this.lastSearchPayload).subscribe({
      next: (blob: Blob) => saveAs(blob, 'Item_Master_Advanced_Search.xlsx'),
      error: (err) => this.errorHandlerService.handleAndAssign(
        err,
        msg => this.apiErrorMessage = msg,
        'Download Failed'
      )
    });
  }

  // Existing/Enriched toggle changed: re-run the last search from page 1 if results are shown
  onModeChange(): void {
    // Reload the value lists of already-chosen attribute columns for the new mode
    this.conditions.controls.forEach((c, i) => {
      const column = c.get('column')?.value;
      if (column) {
        this.loadConditionValues(i, column);
      }
    });
    if (this.hasSearched) {
      this.searchPage = 1;
      if (this.searchResultsTable) {
        this.searchResultsTable.first = 0; // reset PrimeNG paginator UI
      }
      this.searchConditions();
    }
  }

  // Search button: a new search always starts from page 1
  onSearch(): void {
    this.searchPage = 1;
    if (this.searchResultsTable) {
      this.searchResultsTable.first = 0; // reset PrimeNG paginator UI
    }
    this.searchConditions();
  }

  onSearchPage(event: any): void {
    // PrimeNG's lazy-load event carries first/rows (no page field), so derive the page from them
    if (!event || isNaN(event.first) || !event.rows) {
      return;
    }
    // Don't trigger search if no filters have been applied yet
    if (this.searchResults.length === 0 && !this.searchLoading) {
      return;
    }
    const rows = event.rows;
    const page = Math.floor(event.first / rows) + 1;
    // The table also fires this on first render; skip when page and size are unchanged (already loaded)
    if (page === this.searchPage && rows === this.searchPageSize) {
      return;
    }
    this.searchPage = page;
    this.searchPageSize = rows;
    this.searchConditions();
  }

  override loadData(): void {
     this.attributeForm = [];
    // this.attributeList = [...this.attributeMaterList];
    // super.loadData();

  }

  onNounChange() {
    // clear lower-level selections
    this.formData.modifier1 = this.modifierList1.find(m => m.id === 0);
    this.formData.modifier2 = null;
    this.formData.modifier3 = null;
    this.resetAttributes();
    this.loadModifier1();

    // optionally load modifier1 based on noun
    // this.loadModifier1(this.formData.noun);
  }

  onModifier1Change() {
    this.formData.modifier2 = null;
    this.formData.modifier3 = null;
    this.resetAttributes();
    this.loadModifier2();
    // this.loadModifier2(this.formData.modifier1);
  }

  onModifier2Change() {
    this.formData.modifier3 = null;
    this.resetAttributes();
    this.loadModifier3();
    // this.loadModifier3(this.formData.modifier2);
  }

  addAttribute() {

    if (this.attributeForm.find(attribute => attribute.attribute === this.selectedAttributes.id!))
      return;
    else {
      this.resetAttributeSelection();
    }
  }

  private resetAttributeSelection() {
    if (this.selectedAttributes != null) {
      this.attributeForm.push({
        template: this.formData.id!,
        attribute: this.selectedAttributes.id!,
        attributeName: this.selectedAttributes.attribute_value,
        value:0,
        valueName: '',
        sequence_number: this.attributeForm.length + 1,
        mandatory: false,
        shortdescind: false,
        header: false,
        classid: null,
        abbreviation: null
      });
      // remove from attributeList
      this.attributeList = this.attributeList.filter(attr => attr.id !== this.selectedAttributes.id);
      this.selectedAttributes = null!;
    }
    else {
      //reset attributeform sequence numbers
      this.attributeForm = this.attributeForm.map((attr, index) => ({
        ...attr,
        sequence_number: index + 1
      }));
      //readd the value to attributeList
      this.attributeList = this.attributeMaterList.filter(attr => !this.attributeForm.find(a => a.attribute === attr.id));
    }
  }

  public removeAttribute(row: TemplateAttributeModel) {
    this.attributeForm = this.attributeForm.filter(attr => attr.attribute !== row.attribute);
    this.resetAttributeSelection();
     //readd the value to attributeList
      let resetvalue=this.attributeMaterList.find(attr => row.attribute == attr.id)
      if(resetvalue && this.attributeList.findIndex(a=>a.id==resetvalue.id)===-1)
        this.attributeList.push({...resetvalue});
  }

  override onSubmit(form: NgForm): void {
    this.apiErrorMessage = null;
    this.formData.attributes = this.attributeForm;
    form.form.markAllAsTouched();
    if (!form.valid) return;
    if(this.formData.attributes.length===0){
      this.apiErrorMessage = 'At least one attribute is required.';
      return;
    }

    super.onSubmit(form);
  }

  override editRecord(data: TemplateMasterModel): void {  
    this.loadAttributesForTemplate(data)
    super.editRecord(data);

  }

  override resetForm(form: NgForm): void {
    super.resetForm(form);
    this.classificationMasterReset();
  }

  private loadAttributesForTemplate(data: TemplateMasterModel): void {

      //attributeName=attribute_details?.attribute_value
    this.attributeForm = data.attributes ? [...data.attributes] : [];
    this.attributeForm.forEach(attr => {      
      attr.attributeName =  this.attributeMaterList.find(a => a.id === attr.attribute)?.attribute_value;
      this.attributeList = this.attributeList.filter(a => a.id !== attr.attribute);
    });
    this.formData.attributes = this.attributeForm;    

  }

   onModifier3Change() {   
    this.loadAttributeBasedonTemplate();
  }

  populateDefaultConditions(): void {
    this.addCondition();
    // Setup column change listener for the initial condition
    this.setupColumnChangeListener(0);
  }

  setupColumnChangeListener(index: number): void {
    const columnControl = this.conditions.at(index).get('column');
    if (columnControl) {
      columnControl.valueChanges.subscribe((value: string) => {
        if (value) {
          this.onColumnChange(index, value);
        }
      });
    }
  }

  loadAttributeBasedonTemplate() {
    // get classfication master passing querystriing with noun, modifier1, modifier2, modifier3
    //write method to call api and get
    //construct querystring

      let params = new HttpParams()
      .set('noun', this.formData.noun.toString());

    if (this.formData.modifier1) {
      params = params.set('modifier1', this.formData.modifier1.toString() != this.modiferNoneString ? this.formData.modifier1.toString() : '');
    }

    if (this.formData.modifier2) {
      params = params.set('modifier2', this.formData.modifier2.toString() != this.modiferNoneString ? this.formData.modifier2.toString() : '');
    }

    if (this.formData.modifier3) {
      params = params.set('modifier3', this.formData.modifier3.toString() != this.modiferNoneString ? this.formData.modifier3.toString() : '');
    }
    this.apiErrorMessage = null;
    this.apiService.find<TemplateMasterModel>(`classification-master`, params).subscribe({
      next: (data) => {
        if(data.length===0){
          this.attributeForm = [];
          this.templatecode = '';
          this.apiErrorMessage='No template found for the selected Noun/Modifiers combination.';
          return;
        }
        this.attributeForm = data.length>0 && data[0].attributes ? [...data[0].attributes]:[];
        this.templatecode = data[0].template_id.toString();

        // Build column dropdown from attributes for search condition
        this.conditionColumns = this.attributeForm.map(attr => ({
          label: attr.attribute_details?.attribute_value || attr.attributeName || `Attribute ${attr.attribute}`,
          value: attr.attribute.toString()
        }));
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });
  }

  resetAttributes() {
    this.apiErrorMessage = null;
    this.attributeForm = [];
    this.templatecode = '';
    this.conditionColumns = [];
    this.resetSearchForm();
  }

  deleteAll(){
     super.deleteAllRecord('delete-all').subscribe({
       next: () => {            
             this.notify.success('Records Deleted', 'All records deleted successfully');
              this.pageData=[];
              this.classificationMasterReset();
           }
      });
  }

  loadNoun(){
      this.apiService.getDropdown('cm-dropdown', 'noun', {}).subscribe({
      next: (data) => {
        this.nounList = data.map(item => ({
          id: item.noun_id,
          noun_name: item.noun__noun_name
        }));;
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });

  }

  //laod modifer1,2,3 based on noun and previous modifier selection
  private loadModifier1() {
    //api call to get modifier1 based on nounId 
    this.apiService.getDropdown('cm-dropdown', 'modifier1', { noun: this.formData.noun.toString() as unknown as number }).subscribe({
      next: (data) => {
        this.modifierList1 = data.map(item => ({
          id: item.modifier1_id,
          modifier_name: item.modifier1__modifier_name
        }));;
        this.checkNoModifers()
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });
  }

  private loadModifier2() {
    //api call to get modifier2 based on nounId 
    this.apiService.getDropdown('cm-dropdown', 'modifier2', { noun: this.formData.noun.toString() as unknown as number, modifier1: this.formData.modifier1 as unknown as number }).subscribe({
      next: (data) => {
        this.modifierList2 = data.map(item => ({
          id: item.modifier2_id,
          modifier_name: item.modifier2__modifier_name
        }));;
        if (this.modifierList2.length == 0) {
          this.modifierList2.unshift({ id: 0, modifier_name: this.modiferNoneString });
          // only "--" available: auto-select it and cascade to modifier3
          this.formData.modifier2 = 0;
          this.onModifier2Change();
        }
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });

  }

  private loadModifier3() {
    //api call to get modifier3 based on nounId 
    this.apiService.getDropdown('cm-dropdown', 'modifier3', {
      noun: this.formData.noun.toString() as unknown as number,
      modifier1: this.formData.modifier1 as unknown as number,
      modifier2: this.formData.modifier2 as unknown as number
    }).subscribe({
      next: (data) => {
        this.modifierList3 = data.map(item => ({
          id: item.modifier3_id,
          modifier_name: item.modifier3__modifier_name
        }));;
        if (this.modifierList3.length == 0) {
          this.modifierList3.unshift({ id: 0, modifier_name: this.modiferNoneString });
          // only "--" available: auto-select it and load the template
          this.formData.modifier3 = 0;
          this.onModifier3Change();
        }
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });
  }
    
  classificationMasterReset(){
      this.apiErrorMessage = null;
      this.nounList=[];
      this.modifierList1 = [];
      this.modifierList2 = [];
      this.modifierList3 = [];
      this.attributeForm = [];
      this.templatecode = '';
      this.conditionColumns = [];
  }

  override handleFile(event:any){
    super.handleFile(event);
     this.loadNoun();

  }

  checkNoModifers(){
    if(this.modifierList1.length == 1 && this.modifierList1[0].id ==0){
      if(this.modifierList2.length==1){
       this.modifierList2.unshift({ id: 0, modifier_name: this.modiferNoneString });
       this.modifierList2 = [...this.modifierList2]
      }
      if(this.modifierList3.length ==2){
       this.modifierList3.unshift({ id: 0, modifier_name: this.modiferNoneString });
       this.modifierList3 = [...this.modifierList3]
      }
       this.formData.modifier1=0;
       setTimeout(() => {
           this.formData.modifier2= null;           
           this.formData.modifier3= null;
       }, 100);
    
      
      this.loadAttributeBasedonTemplate();
    }
      
  }

}
