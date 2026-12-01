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
  selector: 'app-material-group',
  imports: [SharedModule, ImportExcel],
  templateUrl: './material-group.html',
  styleUrl: './material-group.scss',
})
export class MaterialGroup extends BaseCrudComponent<MaterialGroupModel> {

  endpoint = 'material-group';  
  formData: MaterialGroupModel = { material_group_id: '',material_desc:''}; 
  
  constructor( apiService: ApiService,
     confirmationService: ConfirmationService,    
     notify:NotificationService,
     errorHandlerService: ErrorHandlerService
  ) { 
     super(apiService, confirmationService, notify, errorHandlerService);
  }
}
