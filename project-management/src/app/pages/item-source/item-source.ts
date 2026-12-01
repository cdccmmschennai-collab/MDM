import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { NgForm } from '@angular/forms';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { BasePageCurdComponent } from '../../shared/base-page-curd-component';



@Component({
  selector: 'app-item-source',
  imports: [SharedModule, ImportExcel],
  templateUrl: './item-source.html',
  styleUrl: './item-source.scss',
})
export class ItemSource extends BasePageCurdComponent<ItemSourceModel> {

  endpoint = 'item-source';
  formData: ItemSourceModel = {
    material_code: '', short_desc: '',
    uom: 0,
    discipline: 0,
    material_group: 0,
    classification_template: '',
    enriched_template: '',
    company_code: '',
    basic_text: '',
    internal_comments: '',
    inspection_text: '',
    po_text: ''
  };

  constructor(apiService: ApiService,
    confirmationService: ConfirmationService,
    notify: NotificationService,
    errorHandlerService: ErrorHandlerService
  ) {
    super(apiService, confirmationService, notify, errorHandlerService);
  }


  deleteAll() {
    super.deleteAllRecord('delete-all').subscribe({
      next: () => {
        this.notify.success('Records Deleted', 'All records deleted successfully');
        this.pageData = [];
      }
    });
  }

}
