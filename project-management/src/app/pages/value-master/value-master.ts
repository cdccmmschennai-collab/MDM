import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { BasePageCurdComponent } from '../../shared/base-page-curd-component';
import { ErrorHandlerService } from '../../services/error-handler.service';

@Component({
  selector: 'app-value-master',
  imports: [SharedModule, ImportExcel],
  templateUrl: './value-master.html',
  styleUrl: './value-master.scss',
})
/**
 * Value Master has ~400k rows, so it is paged and searched on the server
 * (same pattern as Manufacturer Reference / Item Source via BasePageCurdComponent).
 */
export class ValueMaster extends BasePageCurdComponent<ValueModel> {

  endpoint = 'value-master';
  formData: ValueModel = { item_value_description: '', item_value_abbreviation: ''};

  /** Keeps the screen's original page size (5, options 5/10/20). */
  override rows = 5;

  private searchDebounce?: ReturnType<typeof setTimeout>;

  constructor( apiService: ApiService,
     confirmationService: ConfirmationService,
     notify:NotificationService,
     errorHandlerService: ErrorHandlerService
  ) {
     super(apiService, confirmationService, notify, errorHandlerService);
  }

  /** The lazy table requests the first page itself, so skip the base class's extra load. */
  override ngOnInit(): void {}

  /** Base version assumes 50 rows per page; honour the rows-per-page dropdown instead. */
  override loadLazy(event: any): void {
    this.rows = event.rows || this.rows;
    this.loadData(Math.floor((event.first || 0) / this.rows) + 1);
  }

  /** Search as you type (like before), but on the server, debounced to one call per pause. */
  onSearchInput(): void {
    clearTimeout(this.searchDebounce);
    this.searchDebounce = setTimeout(() => this.onSearchClick(), 400);
  }

  override clearSearch(): void {
    clearTimeout(this.searchDebounce);
    super.clearSearch();
  }


}
