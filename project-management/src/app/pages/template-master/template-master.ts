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
import { HttpParams } from '@angular/common/http';


@Component({
  selector: 'app-template-master',
  imports: [SharedModule,ImportExcel],
  templateUrl: './template-master.html',
  styleUrl: './template-master.scss',
})
export class TemplateMaster extends BaseCrudComponent<TemplateMasterModel> {
  endpoint = 'template-master';
  formData: TemplateMasterModel = { template_id: 0, noun: null!, modifier1: null!, modifier2: null, modifier3: null, attributes: [] };
  attributeForm: TemplateAttributeModel[] = [{ template: 0, attribute: 0, attributeName: '', sequence_number: 1, mandatory: false, shortdescind: false, header: false, classid: null, abbreviation: null }];
  nounList: NounMaster[] = [];
  modifierList: ModifierMaster[] = []
  attributeList: AttributeMaster[] = [];
  selectedAttributes!: AttributeMaster;
  attributeMaterList: AttributeMaster[] = [];
  

  constructor(apiService: ApiService,
    confirmationService: ConfirmationService,
    notify: NotificationService,
    errorHandlerService: ErrorHandlerService
  ) {
    super(apiService, confirmationService, notify, errorHandlerService);
    this.loadDropdowns();
  }

  loadDropdowns() {

    this.apiService.getAll<NounMaster>('noun-master').subscribe({
      next: (data) => {
        this.nounList = data;
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });

    this.apiService.getAll<ModifierMaster>('modifier-master').subscribe({
      next: (data) => {
        this.modifierList = data;
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });

    this.apiService.getAll<AttributeMaster>('attributes').subscribe({
      next: (data) => {
        this.attributeList = data;
        this.attributeMaterList = data;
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
    this.attributeList = [...this.attributeMaterList];
    // include_source=1: also list (read-only) the templates existing source items use
    // that have no Template Master row
    const params = new HttpParams().set('include_source', '1');
    this.apiService.find<TemplateMasterModel>(this.endpoint, params).subscribe({
      next: (data) => {
        this.pageData = data;
        this.notify.success('Data Loaded', 'Page data loaded successfully');
      },
      error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Load Failed'),
    });
  }

  onNounChange() {
    // clear lower-level selections
    this.formData.modifier1 = this.modifierList.find(m => m.id === 0);
    this.formData.modifier2 = null;
    this.formData.modifier3 = null;

    // optionally load modifier1 based on noun
    // this.loadModifier1(this.formData.noun);
  }

  onModifier1Change() {
    this.formData.modifier2 = null;
    this.formData.modifier3 = null;

    // this.loadModifier2(this.formData.modifier1);
  }

  onModifier2Change() {
    this.formData.modifier3 = null;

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
    this.attributeForm = [];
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
}