import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { NgForm } from '@angular/forms';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { Noun } from '../noun/noun';
import { value } from '@primeuix/themes/aura/knob';
import { HttpParams } from '@angular/common/http';


@Component({
  selector: 'app-classification-master',
  imports: [SharedModule,ImportExcel],
  templateUrl: './classification-master.html',
  styleUrl: './classification-master.scss',
})
export class ClassificationMaster extends BaseCrudComponent<TemplateMasterModel> {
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
    errorHandlerService: ErrorHandlerService
  ) {
    super(apiService, confirmationService, notify, errorHandlerService);
    //this.loadDropdowns();
    this.loadNoun();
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