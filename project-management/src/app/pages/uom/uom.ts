import { Component, OnInit, ViewChild } from '@angular/core';
import { ApiService } from '../../services/apiservice';
import { SharedModule } from '../../shared/shared-module';
import { NgForm } from '@angular/forms';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { BaseCrudComponent } from '../../shared/base-crud.component';


@Component({
  selector: 'app-uom',
  imports: [SharedModule, ImportExcel],
  templateUrl: './uom.html',
  styleUrl: './uom.scss'  
})
export class Uom  extends BaseCrudComponent<UomMaster>  {

  
  endpoint = 'uoms';
  pageTitle = 'UOM Master';
  formData: UomMaster = { uom_code: '', uom_description: '' };
  
  
  constructor( apiService: ApiService,
       confirmationService: ConfirmationService,    
       notify:NotificationService,
       errorHandlerService: ErrorHandlerService
    ) { 
       super(apiService, confirmationService, notify, errorHandlerService);
    }  

}

