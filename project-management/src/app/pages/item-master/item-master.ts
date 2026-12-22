import { ChangeDetectionStrategy, Component, HostListener, QueryList, ViewChild, ViewChildren, inject } from '@angular/core';
import { Router } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { NgForm } from '@angular/forms';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { HttpParams } from '@angular/common/http';
import cloneDeep from 'lodash/cloneDeep';
import { ChangeDetectorRef } from '@angular/core';
import { Table } from 'primeng/table';
import { tree } from '@primeuix/themes/aura/treeselect';
import { ProgressSpinner } from "primeng/progressspinner";
import { DataSource } from '../data-source/data-source';
import { WorkflowMe, WorkflowService, formatDateTime } from '../../services/workflow.service';

@Component({
  selector: 'app-item-master',
  imports: [SharedModule, ProgressSpinner],
  templateUrl: './item-master.html',
  styleUrl: './item-master.scss',
})
export class ItemMaster extends BaseCrudComponent<TemplateMasterModel> {
  endpoint = 'item-master';

  // ---------- Material Code ↗: open a material in a new Material Enrichment Update header tab ----------
  // Used by this page (Material Enrichment) and by Material Enrichment Update (ItemMaster2 extends this class).

  private readonly enrichmentRouter = inject(Router);

  /**
   * Opens the material in a NEW Material Enrichment Update tab of the app (same browser tab): route
   * item-master-2/<id>, which KeepAliveRouteStrategy keeps as its own screen, so the page on screen and its
   * unsaved changes stay as they are under their own tab. Material Enrichment Update reads ?item=&noun=&m1-3=
   * (ItemMaster2.readDeepLink) and loads the material's Class and the material itself.
   */
  openMaterialInTab(itemCode: any, event?: Event): void {
    event?.preventDefault();
    event?.stopPropagation();   // the dropdown must not select it on this screen
    const f: any = this.formData;
    if (!itemCode || !f.noun) return;
    const tabId = Date.now().toString(36);   // unique per opened tab
    this.enrichmentRouter.navigate(['/item-master-2', tabId], { queryParams: {
      item: itemCode, noun: f.noun, m1: f.modifier1 ?? 0, m2: f.modifier2 ?? 0, m3: f.modifier3 ?? 0 } });
  }

  /** Ctrl / Cmd + click on a Material Code option opens it in a new Material Enrichment Update tab instead. */
  onMaterialOptionClick(itemCode: any, event: MouseEvent): void {
    if (event.ctrlKey || event.metaKey) this.openMaterialInTab(itemCode, event);
  }
  formData: TemplateMasterModel = { template_id: 0, noun: null!, modifier1: null!, modifier2: null, modifier3: null, attributes: [], };
  attributeForm: TemplateAttributeModel[] = [{ template: 0, attribute: 0, attributeName: '', value: 0, valueName: '', sequence_number: 1, mandatory: false, shortdescind: false, header: false, classid: null, abbreviation: null }];
  source_item_source: ItemSourceModel = { material_code: '', short_desc: '', uom: 0, discipline: 0, material_group: 0, classification_template: '', enriched_template: '', company_code: '', basic_text: '', internal_comments: '', inspection_text: '', po_text: '' };
  //source_manufacturer_reference: ManufacturerReferenceDetailsModel[] = [{ hers_number: '', material_number: null, manufacturer: 0, manufacturer_part_number: '', oem_part_number: null, oem_model_number: null, oem_serial_number: null, drawing_number: null, position_number: null, tag_number: null, assembly_number: null, material_status: null }];
  source_manufacturer_reference: ManufacturerReferenceDetailsModel[] = [];
  enrished_attributeForm: TemplateAttributeModel[] = [];
  enrshed_item_source: ItemSourceModel = { material_code: '', short_desc: '', uom: 0, discipline: 0, material_group: 0, classification_template: '', enriched_template: '', company_code: '', basic_text: '', internal_comments: '', inspection_text: '', po_text: '' };
  enrished_manufacturer_reference: ManufacturerReferenceDetailsModel[] = [];

  nounList: NounMaster[] = [];
  modifierList1: ModifierMaster[] = [];
  modifierList2: ModifierMaster[] = [];
  modifierList3: ModifierMaster[] = [];
  templateCodeList: genericModel[] = [];
  itemCodeList: genericModel[] = [];
  attributeList: AttributeMaster[] = [];
  selectedAttributes!: AttributeMaster;
  attributeMaterList: AttributeMaster[] = [];
  valueList: ValueModel[] = [];
  templatecode: string = '';
  modiferNoneString = '--';
  value!: string;
  classfication_id!: number;
  enrished_id!: number;
  editedRows: { [key: number]: any } = {};
  isAddAttributeRow: boolean = false;
  isAddManufacturerReference: boolean = false;
  manu_index=1;
  manufacturersList:ManufacturerDetailsModel[]=[];
  isItemMasterEditMode = false;
  nounName!: string;
  modifier1Name!: string;
  modifier2Name!: string;
  modifier3Name!: string;
  selectedRecord: any;
  activeIndexes =  ['0', '1', '2', '3', '4', '5'];; // To keep both sections expanded by default
  txtUOM!: string;
  txtDiscipline!: string;
  txtShortDesc!: string;
  txtCompanyCode!:string;
  itemCodeCount=0;
  isComplete=false;
  isLoadingself=false;
  dataSourceList:DataSource[]=[];

  // ---------- Employee -> Team Leader approval (services/workflow.service.ts, backend ex3/workflow) ----------
  // mode 'direct' (admins, Team Leaders, or the workflow is off): everything below is inactive and saving works
  // exactly as before. mode 'request': Save keeps a private draft, Submit sends it to the employee's Team Leader,
  // and the employee's own draft / rejected change is loaded over the material when it is opened.

  protected readonly workflow = inject(WorkflowService);
  /** The user's workflow mode; null until loaded or when the backend has no workflow (= saves as before). */
  workflowMe: WorkflowMe | null = null;
  private readonly workflowMeSub = this.workflow.me().subscribe(me => this.workflowMe = me);
  /** About this material's change request: own draft loaded, waiting for approval, rejected, someone else's ... */
  workflowNote: { tone: 'info' | 'warn' | 'danger'; text: string } | null = null;
  /** True while this material cannot be saved (own request waiting for approval, or another user's open request). */
  workflowReadOnly = false;
  /** Set by Material Enrichment Update's Submit: the saved change is also sent to the Team Leader. */
  protected workflowSubmit = false;

  /** Save / Submit go to the Team Leader instead of writing the material record. */
  get usesApproval(): boolean {
    return this.workflowMe?.mode === 'request';
  }

  @ViewChild('enrichedAttributeTable') enrichedAttributeTable!: Table;
  @ViewChild('enrichedManfuactureTable') enrichedManufacturerReferenceTable!: Table;


  constructor(apiService: ApiService,
    confirmationService: ConfirmationService,
    notify: NotificationService,
    errorHandlerService: ErrorHandlerService,
    private cdr: ChangeDetectorRef

  ) {
    super(apiService, confirmationService, notify, errorHandlerService);
    this.loadDropdowns();
    this.loadGridDropdownMasterData();
  }

  loadDropdowns() {

    this.apiService.getDropdown('cv-dropdown', 'noun', {},true).subscribe({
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
    this.attributeForm = [];
  }


  override loadData(): void {
    this.attributeForm = [];
    super.loadData();   

  }

  onNounChange() {
    this.resetCancadingDropdowns("n")

  }

  onModifier1Change() {
    this.resetCancadingDropdowns("m1")

  }

  onModifier2Change() {
    this.resetCancadingDropdowns("m2")
  }

  // addAttribute() {
  //   if (this.attributeForm.find(attribute => attribute.attribute === this.selectedAttributes.id!))
  //     return;
  //   else {
  //     this.resetAttributeSelection();
  //   }
  // }

  private resetAttributeSelection() {
    if (this.selectedAttributes != null) {
      this.attributeForm.push({
        template: this.formData.id!,
        attribute: this.selectedAttributes.id!,
        attributeName: this.selectedAttributes.attribute_value,
        value: 0,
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
    let resetvalue = this.attributeMaterList.find(attr => row.attribute == attr.id)
    if (resetvalue && this.attributeList.findIndex(a => a.id == resetvalue.id) === -1)
      this.attributeList.push({ ...resetvalue });
  }

  override onSubmit(form: NgForm): void {
    this.apiErrorMessage = null;
    this.formData.attributes = this.attributeForm;
    form.form.markAllAsTouched();
    if (!form.valid) return;
    if (this.formData.attributes.length === 0) {
      this.apiErrorMessage = 'At least one attribute is required.';
      return;
    }

    super.onSubmit(form);
  }

  override editRecord(data: TemplateMasterModel, form?: any): void {
    //this.loadAttributesForTemplate(data)
    this.resetForm(form);
    this.formData = {
      noun: data.noun,
      modifier1: data.modifier1,
      modifier2: data.modifier2,
      modifier3: data.modifier3,
      template_id: data.template_id,
      item_code: data.item_code
    };
    let templedata = data as any
    this.nounName = templedata.noun_details?.noun_name;
    this.modifier1Name = templedata.modifier1_details?.modifier_name || '-'; 
    this.modifier2Name = templedata.modifier2_details?.modifier_name || '-';
    this.modifier3Name = templedata.modifier3_details?.modifier_name || '-';   
    this.loadAttributeBasedonTemplate(data);
    super.editRecord(data);
    this.isItemMasterEditMode = true;
    this.itemCodeCount=0;
    // Ensure UI reflects the updated display names immediately
    try { this.cdr.detectChanges(); } catch (e) {}

  }

  override resetForm(form: NgForm, isFull = true): void {
    super.resetForm(form);
    this.resetAttributes();
    this.isComplete=false;
  }

  private loadAttributesForTemplate(data: TemplateMasterModel): void {

    //attributeName=attribute_details?.attribute_value
    this.attributeForm = data.attributes ? [...data.attributes] : [];
    this.attributeForm.forEach(attr => {
      attr.attributeName = this.attributeMaterList.find(a => a.id === attr.attribute)?.attribute_value;
      this.attributeList = this.attributeList.filter(a => a.id !== attr.attribute);
    });
    this.formData.attributes = this.attributeForm;

  }

  onModifier3Change() {
    this.resetCancadingDropdowns("m3")

  }

  loadAttributeBasedonTemplate(data?: TemplateMasterModel) {

    let params = new HttpParams()

    if (data) {
      params = params.set('item_code', data.item_code!.toString());
      params = params.set('template_id', data.template_id.toString());
    }
    else {
      if (this.formData.item_code) {
        params = params.set('item_code', this.formData.item_code.toString());
      }
      if (this.formData.template_id) {
        params = params.set('template_id', this.formData.template_id.toString());
      }
    }

    this.apiErrorMessage = null;
    this.apiService.findSingle<itemMasterFullDataModel>(`im-dropdown`, params).subscribe({
      next: (data) => {
        this.enrished_id = 0;
        this.classfication_id = 0;
        if (!data) {
          this.attributeForm = [];
          this.templatecode = '';
          this.apiErrorMessage = 'No template found for the selected Noun/Modifiers combination.';
          return;
        }
        this.attributeForm = data.classification_data?.attributes ? [...data.classification_data.attributes] : [];
        this.attributeForm.forEach(attr => {
          const attributeDetail = attr as any;
          attr.value_id = attributeDetail.value_details?.id;
        });
        this.source_item_source = data.classification_data?.item_source_details ? data.classification_data.item_source_details : null!;
        this.source_manufacturer_reference = data.classification_mf_data ? data.classification_mf_data : null!;
        this.txtUOM =  this.source_item_source.uom_code || '';
        this.txtDiscipline = (this.source_item_source as any)?.discipline_discipline || '';
        this.txtShortDesc = this.source_item_source.short_desc || '';
        this.txtCompanyCode=this.source_item_source.company_code || ';'
        //if enriched data present taken from that object otherise clone from source data
        if (data.enriched_data && data.enriched_data.attributes) {
          this.enrished_id = data.enriched_data.id!;
          this.enrished_attributeForm = cloneDeep(data.enriched_data.attributes);
          this.enrished_attributeForm.forEach(attr => {
            const attributeDetail = attr as any;
            attr.value_id = attributeDetail.value_details?.id;
          });
          this.enrshed_item_source = cloneDeep(this.source_item_source);
          //update basic text and other fields from enriched data
          this.enrshed_item_source.basic_text = data.enriched_data.basic_text;
          this.enrshed_item_source.internal_comments = data.enriched_data.internal_comments;
          this.enrshed_item_source.inspection_text = data.enriched_data.inspection_text;
          this.enrshed_item_source.po_text = data.enriched_data.po_text;
          this.enrished_manufacturer_reference = cloneDeep(data.enriched_mf_data!)
          const formattedDate = data.enriched_data.modified_date ? this.formatToIST(data.enriched_data.modified_date) : '';
          this.apiErrorMessage = `This item is already enriched by user ${data.enriched_data.created_by_username} on ${formattedDate}.`;
        } else {
          this.enrished_attributeForm = cloneDeep(this.attributeForm);
          this.enrshed_item_source = cloneDeep(this.source_item_source)
          this.enrished_manufacturer_reference = cloneDeep(this.source_manufacturer_reference)
        } 
        this.manu_index=1;       
        this.enrished_manufacturer_reference.forEach(mf => {
          mf.uuid = this.manu_index++;
        });
        this.classfication_id = data.classification_data?.id!;
        this.isAddAttributeRow = true;
        this.isAddManufacturerReference = true;

        // Ensure template bindings update after async data load
        try { this.cdr.detectChanges(); } catch (e) {}
        // approval workflow: the employee's own draft goes over the record first (no-op in 'direct' mode)
        this.loadWorkflowDraft(params.get('item_code'), params.get('template_id'), () => this.afterEnrichmentLoaded());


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
    this.enrished_attributeForm = [];
    this.templatecode = '';
    this.attributeForm = [];
    this.source_item_source = { material_code: '', short_desc: '', uom: 0, discipline: 0, material_group: 0, classification_template: '', enriched_template: '', company_code: '', basic_text: '', internal_comments: '', inspection_text: '', po_text: '' };
    this.source_manufacturer_reference = [];
    this.enrished_attributeForm = [];
    this.enrshed_item_source = { material_code: '', short_desc: '', uom: 0, discipline: 0, material_group: 0, classification_template: '', enriched_template: '', company_code: '', basic_text: '', internal_comments: '', inspection_text: '', po_text: '' };
    this.enrished_manufacturer_reference = [];
    this.templatecode = '';
    this.classfication_id = 0;
    this.enrished_id = 0;
    this.isAddAttributeRow = false;
    this.isAddManufacturerReference = false;  
    this.isItemMasterEditMode = false;
    this.activeIndexes = ['0', '1', '2', '3', '4', '5'];; 
    this.txtUOM = '';
    this.txtDiscipline = '';
    this.txtShortDesc = '';
    this.txtCompanyCode='';
    this.isComplete=false;        
  }

  deleteAll() {
    super.deleteAllRecord('delete-all').subscribe({
       next: () => {            
             this.notify.success('Records Deleted', 'All records deleted successfully');
              this.pageData=[];              
           }
      });
  }

  //laod modifer1,2,3 based on noun and previous modifier selection
  private loadModifier1(nounId: number) {
    //api call to get modifier1 based on nounId 
    this.apiService.getDropdown('cv-dropdown', 'modifier1', { noun: nounId },true).subscribe({
      next: (data) => {
        this.modifierList1 = data.map(item => ({
          id: item.modifier1_id,
          modifier_name: item.modifier1__modifier_name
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

  private loadModifier2() {
    //api call to get modifier2 based on nounId 
    this.apiService.getDropdown('cv-dropdown', 'modifier2', { noun: this.formData.noun.toString() as unknown as number, modifier1: this.formData.modifier1 as unknown as number },true).subscribe({
      next: (data) => {
        this.modifierList2 = data.map(item => ({
          id: item.modifier2_id,
          modifier_name: item.modifier2__modifier_name
        }));;
        // The list now holds all Modifiers; "valid" marks those with materials/templates.
        // No valid Modifier 2 (only "--") -> auto-select "--" as before.
        if (this.modifierList2.length == 0 || !data.some(item => item.valid && item.modifier2_id !== 0)) {
          if (!this.modifierList2.some(m => m.id === 0))
            this.modifierList2.unshift({ id: 0, modifier_name: this.modiferNoneString });
          // only "--" available: auto-select it and cascade to modifier3
          this.formData.modifier2 = 0;
          this.resetCancadingDropdowns('m2');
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
    this.apiService.getDropdown('cv-dropdown', 'modifier3', {
      noun: this.formData.noun.toString() as unknown as number,
      modifier1: this.formData.modifier1 as unknown as number,
      modifier2: this.formData.modifier2 as unknown as number
    },true).subscribe({
      next: (data) => {
        this.modifierList3 = data.map(item => ({
          id: item.modifier3_id,
          modifier_name: item.modifier3__modifier_name
        }));;
        // No valid Modifier 3 (only "--") -> auto-select "--" as before.
        if (this.modifierList3.length == 0 || !data.some(item => item.valid && item.modifier3_id !== 0)) {
          if (!this.modifierList3.some(m => m.id === 0))
            this.modifierList3.unshift({ id: 0, modifier_name: this.modiferNoneString });
          // only "--" available: auto-select it and cascade to item codes
          this.formData.modifier3 = 0;
          this.resetCancadingDropdowns('m3');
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

  private loadTemplate() {
    //api call to get modifier3 based on nounId 
    this.apiService.getDropdown('cv-dropdown', 'template', {
      noun: this.formData.noun.toString() as unknown as number,
      modifier1: this.formData.modifier1 as unknown as number,
      modifier2: this.formData.modifier2 as unknown as number,
      modifier3: this.formData.modifier3 as unknown as number
    },true).subscribe({
      next: (data) => {
        if (data.length > 0) {
          this.templateCodeList = data.map(item => ({
            id: item.template_id,
            label: item.template_id.toString()
          }));
        } else {
          this.templateCodeList = [];
        }
        // only one template for this noun/modifier combination: auto-select it
        if (this.templateCodeList.length === 1) {
          this.formData.template_id = this.templateCodeList[0].id as unknown as number;
        }
        this.loadItemCode();
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });
  }

  private loadItemCode() {
    //api call to get modifier3 based on nounId 
    this.apiService.getDropdown('cv-dropdown', 'item_code', {
      noun: this.formData.noun.toString() as unknown as number,
      modifier1: this.formData.modifier1 as unknown as number,
      modifier2: this.formData.modifier2 as unknown as number,
      modifier3: this.formData.modifier3 as unknown as number,
      // 0 / empty = no template chosen -> all item codes for the noun/modifiers
      template_id: (this.formData.template_id || null) as unknown as number
    },true).subscribe({
      next: (data) => {
        if (data.length > 0) {
          this.itemCodeList = data.map(item => ({
            id: item.item_code,
            label: item.item_code,
            template_id:item.template_id
          }));
        } else {
          this.itemCodeList = [];
        }
        this.itemCodeCount = this.itemCodeList.length;
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });
  }

  onTemplateCodeChange() {
    this.resetCancadingDropdowns("t")
  }

  onItemCodeChange(event: any) {
     const selectedId = event.value;

  const selectedItem = this.itemCodeList.find(
    item => item.id === selectedId
  );

  if (selectedItem) {
    this.formData.template_id = Number(selectedItem.template_id);
  } else {
    this.formData.template_id = 0;
  }

    this.resetCancadingDropdowns("ic")  
    this.loadAttributeBasedonTemplate();
  }


  loadManufactureReference(material_number: string) {

    let params = new HttpParams()
      .set('material_number', material_number);

    this.apiErrorMessage = null;
    this.apiService.find<ManufacturerReferenceDetailsModel[]>(`manufacturer-reference`, params).subscribe({
      next: (data) => {
        if (data.length === 0) {
          this.attributeForm = [];
          this.templatecode = '';
          this.apiErrorMessage = 'No template found for the selected Noun/Modifiers combination.';
          return;
        }
        this.source_manufacturer_reference = data[0];
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });
  }

  saveEnrichedData() {
    this.apiErrorMessage = null;

    //attribute is mandatory atleast one should be available
    if (this.enrished_attributeForm.length === 0) {
      this.apiErrorMessage = 'At least one attribute is required in enriched data.';
      this.notify.error('Validation Error', 'Please add at least one attribute in the enriched data before saving.');
      return;
    }

    //manufacture reference is mandatory atleast one should be available
    // if (this.enrished_manufacturer_reference.length === 0) {
    //   this.apiErrorMessage = 'At least one manufacturer reference is required in enriched data.';
    //   this.notify.error('Validation Error', 'Please add at least one manufacturer reference in the enriched data before saving.');
    //   return;
    // }
  

    //again validate attribut form for duplicate attribute selection
    const attributeSet = new Set();
    for (let attr of this.enrished_attributeForm) {
      if (attributeSet.has(attr.attribute)) {
        this.apiErrorMessage = 'Duplicate attribute selection in enriched data. Please ensure each attribute is selected only once.';
        this.notify.error('Duplicate Attribute', 'Each attribute can only be selected once in the enriched data. Please review your selections.');
        return;
      }
      attributeSet.add(attr.attribute);
    }
    //again validate manufacturer reference for material number and manufacturer selection
      for (let mf of this.enrished_manufacturer_reference) {
        if(mf.material_number != this.formData.item_code || mf.manufacturer === 0){
          this.apiErrorMessage = 'Manufacturer reference must have material number same as item code and manufacturer must be selected.';
          this.notify.error('Invalid Manufacturer Reference', 'Please ensure that the material number matches the item code and a manufacturer is selected for all manufacturer references.');
          return;
        }
      }

      //check dublicate manufacturer reference selection
      const mfSet = new Set();
      for (let mf of this.enrished_manufacturer_reference) {
        const mfKey = `${mf.material_number}-${mf.manufacturer}`;
        if (mfSet.has(mfKey)) {
          this.apiErrorMessage = 'Duplicate manufacturer reference selection in enriched data. Please ensure each manufacturer reference is unique.';
          this.notify.error('Duplicate Manufacturer Reference', 'Each manufacturer reference must be unique in the enriched data. Please review your selections.');
          return;
        }
        mfSet.add(mfKey);
      }


    const enrichedData: itemMasterFullDataModel = {
      enriched_data: this.buildItemMasterFromForm(),
      enriched_mf_data: this.enrished_manufacturer_reference,
      isenrichedCompleted:this.isComplete,
      ...this.saveExtras()
    };

    // approval workflow: the change is kept as a draft / sent to the Team Leader, the record is not written
    if (this.usesApproval) {
      this.saveForApproval(enrichedData);
      return;
    }

    this.apiService.updateItemMaster<itemMasterFullDataModel>(`im-dropdown`, this.formData.id!, enrichedData).subscribe({
      next: () => {
        this.resetAttributes();
        this.loadDropdowns();
        this.resetCancadingDropdowns("n");
        this.loadData();
        this.notify.success('Record Updated', 'Enriched data has been saved.');        

      },
      error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Save Failed'),
    });
  }

  // ---------- approval workflow ----------

  /**
   * After a material has loaded: in 'request' mode, put the user's own open change (draft, submitted or
   * rejected) over it and say so; note another user's open request. Then done(). 'direct' mode: just done().
   */
  protected loadWorkflowDraft(itemCode: string | null, templateId: string | null, done: () => void): void {
    this.workflowNote = null;
    this.workflowReadOnly = false;
    this.workflow.me().subscribe(me => {
      this.workflowMe = me;
      if (me?.mode !== 'request' || !itemCode || !Number(templateId)) { done(); return; }
      this.workflow.openRequest(itemCode, Number(templateId)).subscribe({
        next: ({ request, other }) => {
          const tl = me.team?.leader?.name || 'your Team Leader';
          if (request) {
            this.applyRequestPayload(request.payload);
            if (request.status === 'REJECTED') {
              this.workflowNote = { tone: 'danger', text: `Rejected by ${request.reviewer_name || tl}: "${request.remarks}". ` +
                'Your change is loaded below: correct it and submit again.' };
            } else if (request.status === 'PENDING_PM') {
              this.workflowReadOnly = true;
              this.workflowNote = { tone: 'warn', text: `Approved by ${request.tl_reviewer_name || tl} on ` +
                `${formatDateTime(request.tl_decided_at)}, waiting for Project Manager approval. Your submitted change ` +
                'is shown; it cannot be changed until it is approved or rejected.' };
            } else if (request.status === 'SUBMITTED') {
              this.workflowReadOnly = true;
              this.workflowNote = { tone: 'warn', text: `Submitted to ${tl} on ${formatDateTime(request.submitted_at)}, ` +
                'waiting for approval. Your submitted change is shown; it cannot be changed until it is approved or rejected.' };
            } else {
              this.workflowNote = { tone: 'info', text: `Your draft (saved ${formatDateTime(request.updated_at)}) is loaded. ` +
                'Only you can see it until you submit it.' };
            }
          } else if (other) {
            this.workflowReadOnly = true;
            this.workflowNote = { tone: 'warn', text: `${other.author} has an open change request for this material ` +
              `(${other.status_label}). Your changes cannot be saved until it is approved or withdrawn.` };
          }
          try { this.cdr.detectChanges(); } catch (e) {}
          done();
        },
        error: () => done(),
      });
    });
  }

  /** Puts a saved change (body of a save: enriched_data, enriched_mf_data) on the enriched side of the form. */
  private applyRequestPayload(payload: any): void {
    const enriched = payload?.enriched_data || {};
    if (Array.isArray(enriched.attributes)) this.enrished_attributeForm = cloneDeep(enriched.attributes);
    const src: any = this.enrshed_item_source;
    if (src) {
      for (const k of ['short_desc', 'company_code', 'basic_text', 'internal_comments', 'inspection_text', 'po_text']) {
        if (enriched[k] !== undefined) src[k] = enriched[k];
      }
    }
    if (Array.isArray(payload?.enriched_mf_data)) {
      this.enrished_manufacturer_reference = cloneDeep(payload.enriched_mf_data);
      this.manu_index = 1;
      this.enrished_manufacturer_reference.forEach(mf => mf.uuid = this.manu_index++);
    }
  }

  /** 'request' mode save: draft (Save / Save Draft) or draft + submit to the Team Leader (Submit). */
  private saveForApproval(body: itemMasterFullDataModel): void {
    const submit = this.workflowSubmit;
    this.workflowSubmit = false;
    this.workflow.save(body, submit).subscribe({
      next: () => {
        if (this.afterRequestSaved(submit)) {
          if (submit) {
            const tl = this.workflowMe?.team?.leader?.name || 'your Team Leader';
            this.notify.success('Submitted for approval', `Sent to ${tl}. The material is updated when it is ` +
              'approved. The next material is open.');
          } else {
            this.notify.success('Draft saved', 'Only you can see it. Submit it when ready for approval. ' +
              'The next material is open.');
          }
          return;
        }
        // same as after a direct save
        this.resetAttributes();
        this.loadDropdowns();
        this.resetCancadingDropdowns("n");
        this.loadData();
        const tl = this.workflowMe?.team?.leader?.name || 'your Team Leader';
        if (submit) this.notify.success('Submitted for approval', `Sent to ${tl}. The material is updated when it is approved.`);
        else this.notify.success('Draft saved', 'Only you can see it. Submit it when ready for approval.');
      },
      error: (err) => {
        const msg = WorkflowService.message(err, 'Save failed.');
        this.apiErrorMessage = msg;
        this.notify.error(submit ? 'Submit Failed' : 'Save Failed', msg);
      },
    });
  }

  /** Called after Save Draft or Submit to TL (approval workflow) succeeded. true = the page moved on by itself
   *  (no reset of the selection); false = the usual reset. Material Enrichment Update opens the next material. */
  protected afterRequestSaved(submitted: boolean): boolean { return false; }

  /** Extra fields sent with a save. None here; Material Enrichment Update adds its editing lock. */
  protected saveExtras(): object { return {}; }

  /** Called after a material's enrichment data has loaded. No-op here; Material Enrichment Update overrides it. */
  protected afterEnrichmentLoaded(): void {}

  private buildItemMasterFromForm(): ItemMasterModel {
    const source = this.enrshed_item_source;
    return {
      id: this.enrished_id,
      template_id: this.formData.template_id,
      item_code: this.formData.item_code ?? null,

      noun: this.formData.noun,
      modifier1: this.formData.modifier1 && this.formData.modifier1 != 0 ? this.formData.modifier1 : null,
      modifier2: this.formData.modifier2 && this.formData.modifier2 != 0 ? this.formData.modifier2 : null,
      modifier3: this.formData.modifier3 && this.formData.modifier3 != 0 ? this.formData.modifier3 : null,

      attributes: this.enrished_attributeForm,
      item_source_details: source ? { ...source } : undefined,

      basic_text: this.enrshed_item_source?.basic_text ?? '',
      internal_comments: this.enrshed_item_source?.internal_comments ?? '',
      inspection_text: this.enrshed_item_source?.inspection_text ?? '',
      po_text: this.enrshed_item_source?.po_text ?? '',

      uom: this.enrshed_item_source?.uom ?? 0,
      discipline: this.enrshed_item_source?.discipline ?? 0,
      material_group: this.enrshed_item_source?.material_group ?? 0,
      classification_template: this.enrshed_item_source?.classification_template ?? '',

      short_desc: this.enrshed_item_source?.short_desc ?? '',
      company_code: this.enrshed_item_source?.company_code ?? '',
      // null for source-only items (no existing ClassificationValue record)
      classification: this.classfication_id || null as unknown as number
    };
  }

  loadGridDropdownMasterData() {
    //get attribute master data
    // this.apiService.getAll<AttributeMaster>('attributes').subscribe({
    //   next: (data) => {
    //     this.attributeMaterList = data.map(item => ({ id: item.id, attribute_value: item.attribute_value }));;
    //     this.attributeList = cloneDeep(this.attributeMaterList);
    //   },
    //   error: (err) =>
    //     this.errorHandlerService.handleAndAssign(
    //       err,
    //       msg => this.apiErrorMessage = msg,
    //       'Load Failed'
    //     ),
    // });
    // Value master (~400k rows) is no longer loaded up front; the value autocomplete
    // searches the server instead (see searchValues).

    this.apiService.getAll<DataSource>('data-source').subscribe({
      next: (data) => {
        this.dataSourceList = data;
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });

    this.loadManufacturers();

  }


  onRowSave(row: any,event:any) {
   
    //check is attibute already exist in form
    if (this.enrished_attributeForm.find(attr => attr.attribute === row.attribute && attr.sequence_number !== row.sequence_number)) {
      this.apiErrorMessage = 'Attribute already added in the form.';
      this.notify.error('Duplicate Attribute', 'This attribute is already added. Please select a different attribute.');
      event.preventDefault();
      return;
    }

    row.value_details = this.valueList.find(v => v.id === row.value_id);
    row.attribute_details = this.attributeMaterList.find(a => a.id === row.attribute);

    this.editedRows[row.sequence_number] = { ...row };
    this.editedRows[row.sequence_number].value_details = this.valueList.find(v => v.id === row.value_id);
    this.editedRows[row.sequence_number].value = row.value_id;
    this.editedRows[row.sequence_number].attribute_details = this.attributeMaterList.find(a => a.id === row.attribute);

   this.enrished_attributeForm = this.enrished_attributeForm.map(attr => {
      if (attr.sequence_number === row.sequence_number) {
        return { ...this.editedRows[row.sequence_number] };
      } else {
        return attr;
      }
    });    
    
    delete this.editedRows[row.sequence_number];
    
    this.isAddAttributeRow = true;

  }

  // Cancel edit
  onRowCancel(row: any) {
    delete this.editedRows[row.sequence_number];
    //remove form enrished attibute form
    if (row.value_id === 0)
      this.enrished_attributeForm = this.enrished_attributeForm.filter(attr => attr.sequence_number !== row.sequence_number);

    this.isAddAttributeRow = true;
  }

  onRowEditInit(row: any) {
    //this.cdr.detectChanges();
    this.isAddAttributeRow = false
  }

  addAttribute() {
    //get last sequence number and add 1 to it for new row
    this.enrished_attributeForm.push({
      template: this.formData.id!,
      attribute: 0,
      attributeName: '',
      value: 0,
      valueName: '',
      sequence_number: this.enrished_attributeForm.length > 0 ? Math.max(...this.enrished_attributeForm.map(a => a.sequence_number)) + 1 : 1,
      mandatory: false,
      shortdescind: false,
      header: false,
      classid: null,
      abbreviation: null,
      value_id: 0
    });
    this.isAddAttributeRow = false;
    this.editedRows[this.enrished_attributeForm.length] = this.enrished_attributeForm[this.enrished_attributeForm.length - 1];
    this.enrichedAttributeTable.initRowEdit(this.enrished_attributeForm[this.enrished_attributeForm.length - 1]);

  }

  addManufacturerReference() {
    this.enrished_manufacturer_reference.push({
      id: 0,
      material_number: null,
      manufacturer: 0,
      manufacturer_part_number: '',
      oem_part_number: null,
      oem_model_number: null,
      oem_serial_number: null,
      drawing_number: null,
      position_number: null,
      tag_number: null,
      assembly_number: null,
      material_status: null,
      hers_number: '',
      uuid: this.manu_index++
    });
    this.isAddManufacturerReference = false;
    const newRecord = this.enrished_manufacturer_reference[this.enrished_manufacturer_reference.length - 1];
    this.editedRows[newRecord.uuid!] = newRecord;
    this.enrichedManufacturerReferenceTable.initRowEdit(newRecord);
  }

  onRowEditInitManufacture(record: any) {
    this.isAddManufacturerReference = false;
  }

  onRowSaveManufacture(record: any) {
    record.manufacturer_number= this.manufacturersList.find(mf => mf.id === record.manufacturer)?.manufacturer_code || '';
    //check manfuacturer reference has item_code  equal to material_number and manufacturer equal to manufacturer id then only allow to save
    if(record.material_number != this.formData.item_code || record.manufacturer === 0){
      this.apiErrorMessage = 'Manufacturer reference must have material number same as item code and manufacturer must be selected.';
      this.notify.error('Invalid Manufacturer Reference', 'Please ensure that the material number matches the item code and a manufacturer is selected.');
      return;
    }
    this.apiErrorMessage = null;
    
    this.editedRows[record.uuid] = { ...record };

    this.enrished_manufacturer_reference = this.enrished_manufacturer_reference.map(mf => {
      if (mf.uuid === record.uuid) {
        return { ...this.editedRows[record.uuid] };
      } else {
        return mf;
      }    });
    delete this.editedRows[record.uuid];
    this.isAddManufacturerReference = true;
  }

  onRowCancelManufacture(record: any) {
     delete this.editedRows[record.uuid];
    //remove form enrished attibute form
    if (record.id === 0)
      this.enrished_manufacturer_reference = this.enrished_manufacturer_reference.filter(mf => mf.uuid !== record.uuid);

    this.isAddManufacturerReference = true;
    
  }


  resetCancadingDropdowns(level: string) {
    if (level === 'n') {
      this.formData.modifier1 = this.modifierList1.find(m => m.id === 0);
      this.formData.modifier2 = null;
      this.formData.modifier3 = null;
      this.formData.template_id = 0;
      this.formData.item_code = undefined;
      this.modifierList1 = [];
      this.modifierList2 = [];
      this.modifierList3 = [];
      this.templateCodeList = [];
      this.itemCodeList = [];
      this.loadModifier1(this.formData.noun.toString() as unknown as number);
      this.itemCodeCount=0;
    }
    else if (level === 'm1') {
      this.formData.modifier2 = null;
      this.formData.modifier3 = null;
      this.formData.template_id = 0;
      this.formData.item_code = undefined;
      this.modifierList2 = [];
      this.modifierList3 = [];
      this.templateCodeList = [];
      this.itemCodeList = [];
      this.loadModifier2();
      this.itemCodeCount=0;
    }
    else if (level === 'm2') {
      this.formData.modifier3 = null;
      this.formData.template_id = 0;
      this.formData.item_code = undefined;        
      this.modifierList3 = [];
      this.templateCodeList = [];
      this.itemCodeList = [];
      this.loadModifier3();
      this.itemCodeCount=0;
    }
    else if (level === 'm3') {
      this.formData.template_id = 0;
      this.formData.item_code = undefined;
      this.templateCodeList = [];
      this.itemCodeList = [];
      this.loadTemplate(); // loads item codes once the template list is in
      this.itemCodeCount=0;
    }
    else if (level === 't') {
      this.formData.item_code = undefined;
      this.itemCodeList = [];
      this.itemCodeCount = 0;
      this.loadItemCode();
    }
    this.resetAttributes();
  }

  // Format UTC datetime to IST (UTC+5:30)
  private formatToIST(utcDate: string): string {
    const date = new Date(utcDate);
    // Create IST formatter (UTC+5:30)
    const istFormatter = new Intl.DateTimeFormat('en-IN', {
      timeZone: 'Asia/Kolkata',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
      hour12: false
    });
    const parts = istFormatter.formatToParts(date);
    const dateObj = {
      year: parts.find(p => p.type === 'year')?.value,
      month: parts.find(p => p.type === 'month')?.value,
      day: parts.find(p => p.type === 'day')?.value,
      hour: parts.find(p => p.type === 'hour')?.value,
      minute: parts.find(p => p.type === 'minute')?.value,
      second: parts.find(p => p.type === 'second')?.value
    };
    return `${dateObj.year}-${dateObj.month}-${dateObj.day} ${dateObj.hour}:${dateObj.minute}:${dateObj.second} IST`;
  }

  confirmDelete(row: any, index: number, isAttribute: boolean = true) {
  this.confirmationService.confirm({
    message: isAttribute ? 'Are you sure you want to delete this attribute?' : 'Are you sure you want to delete this manufacturer reference?',
    acceptLabel: 'Yes',
    rejectLabel: 'No',
    accept: () => {
        if (isAttribute) {
            this.deleteRow(index);
          } else {
            this.deleteManufacturerReference(index);  
          }
        }
  });
}

  deleteRow(index: number) {
    this.enrished_attributeForm.splice(index, 1);
    this.isAddAttributeRow = true;
  }

  deleteManufacturerReference(index: number) {
    this.enrished_manufacturer_reference.splice(index, 1);
    this.isAddManufacturerReference = true;
  }

  
  loadManufacturers(): void {
    this.apiService.getAll<ManufacturerDetailsModel>('manufacturer-details').subscribe({
      next: (data) => {
        this.manufacturersList = data;
      },
      error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Load Manufacturers Failed'),
    });
  } 
  message = '';
  
  //  onEditInit(event: any) {
  //   this.message = 'OnEditInit' + JSON.stringify(event);
  //   console.log('OnEditInit', event);
  

  // }
  // onEditComplete(event: any) {
  //   this.message = 'OnEditComplete' + JSON.stringify(event);
  //   console.log('OnEditComplete', event);
  // }

  onValueChange(event:any,index:any,valueid:any){
    let valuedetails=this.valueList.find(i=>i.id==valueid);
      this.enrished_attributeForm[index].value_id=valueid;
      

      (this.enrished_attributeForm[index] as any) .value_details.item_value_description= valuedetails?.item_value_description
  }

  getSelectedItem(row:any) {
    this.cdr.detectChanges();
    return this.valueList.find(item => item.id === row.value_id);

}

 //@ViewChild('dropdown') dropdown!: any;
onDropdownShow(dropdown: any) {
  //    setTimeout(() => {
  //   const panel = dropdown.overlayViewChild?.nativeElement;
  //   if (panel) {
  //     panel.style.height = '250px';
  //   }

  //   dropdown.virtualScroller?.refresh();
  // }, 50);
// console.log('VirtualScroller instance: calling method');
//    setTimeout(() => {
//     const vs = this.dropdown.overlayViewChild?.virtualScroller;

//     if (vs) {
//       console.log('VirtualScroller instance:', vs);

//       // Force refresh
//       vs.refresh();

//       // Scroll to specific index
//       vs.scrollToIndex(0);

//       // Scroll to specific position
//       vs.scrollTo({ top: 0 });
//     }
//   },500);

//  setTimeout(() => {
//     const scroller = dropdown.scroller;

//     if (scroller) {
//       console.log('Scroller found:', scroller);

//       // Force recalculation
//       //scroller.refresh();

//       // Scroll to index
//       scroller.scrollToIndex(0);

//       // Scroll to top pixel
//       scroller.scrollTo({ top: 0 });
//     }
//   }, 5000);

  // requestAnimationFrame(() => {
  //   requestAnimationFrame(() => {

  //     // 1️⃣ Force overlay reposition
  //     dropdown.overlayViewChild?.alignOverlay();

  //     // 2️⃣ Force scroller recalculation
  //     dropdown.scroller?.refresh();

  //   });
  // });

  //  const panel = dropdown.overlayViewChild?.el?.nativeElement;

  // if (panel) {
  //   panel.style.height = '250px';
  //   panel.style.maxHeight = '250px';
  // }

  // requestAnimationFrame(() => {
  //   dropdown.scroller?.refresh();
  // });
}

startEdit(row: any) {
    this.enrichedAttributeTable.initRowEdit(row);
}


filteredValues: any[] = [];

filterValues(event: any) {
    const query = (event.query || '').toLowerCase();

    this.filteredValues = this.valueList.filter(item =>
        item.item_value_abbreviation?.toLowerCase().includes(query) ||
        item.item_value_description?.toLowerCase().includes(query)
    );
}

// onValueSelect(row: any, event: any) {
//     const selected = event;
//     row.value_id = selected.id;
//     row.value_details = selected;
// }

editingRowId: any = null;

onEditInit(event: any) {
  //this.editingRowId = event.data.id;
  // const row = event.data;

  // // preload text (NOT object)
  // row.valueText = row.value_details?.item_value_description;
}

onEditComplete(event: any) {
  this.editingRowId = null;
}

searchTimeout: any;

private valueSearchSeq = 0;
private readonly VALUE_PAGE_SIZE = 100;

/**
 * Value autocomplete: server-side search on value-master (description OR abbreviation contains
 * the text, case-insensitive). The server ranks exact, then starts-with, then contains matches.
 * The first page loads here; further pages load as the user scrolls (see loadMoreValues).
 */
searchValues(event: any, row: any) {
  clearTimeout(this.searchTimeout);
  this.searchTimeout = setTimeout(() => {
    const query = (event.query || '').trim();
    const seq = ++this.valueSearchSeq;   // ignore responses from older keystrokes
    row._valueQuery = query;
    row._valueNextPage = null;
    row._valueLoading = true;

    this.apiService.getAllWithPage<ValueModel>('value-master', 1, this.VALUE_PAGE_SIZE, query).subscribe({
      next: (res) => {
        if (seq !== this.valueSearchSeq) return;
        const result = this.mapValues(res);
        row.filteredValues = result;
        row._valueNextPage = res?.next ? 2 : null;
        row._valueLoading = false;
        this.rememberValues(result);
      },
      error: (err) => {
        if (seq !== this.valueSearchSeq) return;
        row.filteredValues = [];
        row._valueLoading = false;
        this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Value Search Failed');
      },
    });
  }, 300);
}

/** Fetch the next page of value suggestions when the user scrolls near the end of the list. */
loadMoreValues(event: any, row: any) {
  const loaded = row.filteredValues?.length || 0;
  if (!row._valueNextPage || row._valueLoading || (event?.last ?? 0) < loaded - 10) return;

  const seq = this.valueSearchSeq;   // a new keystroke makes this page stale
  const page = row._valueNextPage;
  row._valueLoading = true;

  this.apiService.getAllWithPage<ValueModel>('value-master', page, this.VALUE_PAGE_SIZE, row._valueQuery).subscribe({
    next: (res) => {
      if (seq !== this.valueSearchSeq) return;
      const more = this.mapValues(res);
      row.filteredValues = [...(row.filteredValues || []), ...more];
      row._valueNextPage = res?.next ? page + 1 : null;
      row._valueLoading = false;
      this.rememberValues(more);
    },
    error: (err) => {
      row._valueLoading = false;
      this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Value Search Failed');
    },
  });
}

private mapValues(res: any): ValueModel[] {
  return (res?.results || []).map((item: ValueModel) => ({
    id: item.id,
    item_value_description: item.item_value_description,
    item_value_abbreviation: item.item_value_abbreviation,
  }));
}

/** valueList now caches values the user has searched/picked (lookups by id still work for them). */
protected rememberValues(values: ValueModel[]) {
  const known = new Set(this.valueList.map(v => v.id));
  for (const v of values) {
    if (!known.has(v.id)) { this.valueList.push(v); known.add(v.id); }
  }
}

onValueSelect(event: any, row: any, index: number) {
  const selected = event; // full object

  // ✅ store ID (important for backend)
  row.value_id = selected.value.id;
  row.valueText = selected.value.item_value_description; // for UI display

  // ✅ store full object (for UI display)
  // row.value_details = selected;

  // ✅ optional: call your existing logic
  let valuedetails=selected.value;
  this.enrished_attributeForm[index].value_id=row.value_id;
  const attr = this.enrished_attributeForm[index] as any;
  if (!attr.value_details) attr.value_details = {}; // empty field (no value yet): create it so the pick is displayed
  attr.value_details.item_value_description= valuedetails?.item_value_description
}
}