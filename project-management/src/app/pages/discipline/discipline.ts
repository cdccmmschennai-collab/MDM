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
  selector: 'app-discipline',
  imports: [SharedModule, ImportExcel],
  templateUrl: './discipline.html',
  styleUrl: './discipline.scss',
})
export class Discipline extends BaseCrudComponent<DisciplineModel>  {  
  endpoint = 'discipline';  
  formData: DisciplineModel = { discipline: ''};

    constructor( apiService: ApiService,
       confirmationService: ConfirmationService,    
       notify:NotificationService,
       errorHandlerService: ErrorHandlerService
    ) { 
       super(apiService, confirmationService, notify, errorHandlerService);
    }
  

  }

