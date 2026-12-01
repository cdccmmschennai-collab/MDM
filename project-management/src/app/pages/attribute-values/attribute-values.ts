import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { NgForm } from '@angular/forms';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';


@Component({
  selector: 'app-attribute-values',
  imports: [SharedModule, ImportExcel],
  templateUrl: './attribute-values.html',
  styleUrl: './attribute-values.scss',
})
export class AttributeValues extends BaseCrudComponent<AttributeValuesModel> {

  endpoint = 'attributevalues';  
  formData: AttributeValuesModel = { attribute_units: ''}; 
  
  constructor( apiService: ApiService,
     confirmationService: ConfirmationService,    
     notify:NotificationService,
     errorHandlerService: ErrorHandlerService
  ) { 
     super(apiService, confirmationService, notify, errorHandlerService);
  }



}
