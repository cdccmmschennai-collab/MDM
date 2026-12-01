import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { NgForm } from '@angular/forms';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';

@Component({
  selector: 'app-manufacturer-profile',
  imports: [SharedModule, ImportExcel],
  templateUrl: './manufacturer-profile.html',
  styleUrl: './manufacturer-profile.scss',
})
export class ManufacturerProfile extends BaseCrudComponent<ManufacturerProfileModel> {

  endpoint = 'manufacturer-profile';  
  formData: ManufacturerProfileModel = { manufacturer_profile_ref: ''};

  constructor( apiService: ApiService,
       confirmationService: ConfirmationService,    
       notify:NotificationService,
       errorHandlerService: ErrorHandlerService
    ) { 
       super(apiService, confirmationService, notify, errorHandlerService);
    }  

}
