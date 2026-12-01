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
  selector: 'app-manufacturer-details',
  imports: [SharedModule, ImportExcel],
  templateUrl: './manufacturer-details.html',
  styleUrl: './manufacturer-details.scss',
})
export class ManufacturerDetails extends BaseCrudComponent<ManufacturerDetailsModel> {
  endpoint = 'manufacturer-details';
  formData: ManufacturerDetailsModel = { manufacturer_name: '', manufacturer_code: '' };

  constructor(apiService: ApiService,
    confirmationService: ConfirmationService,
    notify: NotificationService,
    errorHandlerService: ErrorHandlerService
  ) {
    super(apiService, confirmationService, notify, errorHandlerService);
  }

  allowOnlyDigits(event: KeyboardEvent) {
    const charCode = event.charCode || event.keyCode;

    // Block anything that is not 0–9
    if (charCode < 48 || charCode > 57) {
      event.preventDefault();
    }
  }


}
