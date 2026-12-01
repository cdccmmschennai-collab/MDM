import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { NgForm } from '@angular/forms';
import { BaseCrudComponent } from '../../shared/base-crud.component';

@Component({
  selector: 'app-itemcategory',
  imports: [SharedModule, ImportExcel],
  templateUrl: './itemcategory.html',
  styleUrl: './itemcategory.scss',
})
export class Itemcategory extends BaseCrudComponent<ItemCategoryModel> {
  
  endpoint = 'item-category';  
  formData: ItemCategoryModel = { item_category: ''};
  
    constructor( apiService: ApiService,
     confirmationService: ConfirmationService,    
     notify:NotificationService,
     errorHandlerService: ErrorHandlerService
  ) { 
     super(apiService, confirmationService, notify, errorHandlerService);
  }


  }

