import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { ManufacturerDetails } from '../manufacturer-details/manufacturer-details';
import { BasePageCurdComponent } from '../../shared/base-page-curd-component';


@Component({
  selector: 'app-manufacturer-reference',
  imports: [SharedModule, ImportExcel],
  templateUrl: './manufacturer-reference.html',
  styleUrl: './manufacturer-reference.scss',
})
export class ManufacturerReference extends BasePageCurdComponent<ManufacturerReferenceDetailsModel>  {
endpoint = 'manufacturer-reference';  
  formData: ManufacturerReferenceDetailsModel = {  
  hers_number: '',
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
  material_status: null}; 

  selectedManufacturer!:ManufacturerDetailsModel;
  manufacturersList:ManufacturerDetailsModel[]=[];
  
  constructor( apiService: ApiService,
     confirmationService: ConfirmationService,    
     notify:NotificationService,
     errorHandlerService: ErrorHandlerService
  ) { 
     super(apiService, confirmationService, notify, errorHandlerService);
  }

  // Load manufacturers for dropdown
  override ngOnInit(): void {
    super.ngOnInit();
    this.loadManufacturers();
  }

  loadManufacturers(): void {
    this.apiService.getAll<ManufacturerDetailsModel>('manufacturer-details').subscribe({
      next: (data) => {
        this.manufacturersList = data;
      },
      error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Load Manufacturers Failed'),
    });
  } 
}
