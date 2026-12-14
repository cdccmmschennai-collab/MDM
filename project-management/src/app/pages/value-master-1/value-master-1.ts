import { Component } from '@angular/core';
import { NgForm } from '@angular/forms';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ValueMaster } from '../value-master/value-master';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Value Master 1: the Value Master screen (same records, behaviour and permissions) as a page of its own,
 * with its own route and role permissions, and the UOM Master 1 layout: a header action bar
 * (Search, Add Value, Mass Upload, Export All) and the Add/Edit form in a dialog.
 *
 * Everything else is inherited unchanged from ValueMaster / BasePageCurdComponent: server-side paging
 * (lazy table, ~400k rows), debounced server-side search, CRUD, upload, export and permissions.
 * The members below only control the dialog, the row spacing and the default page size.
 */
@Component({
  selector: 'app-value-master-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm],
  templateUrl: './value-master-1.html',
  styleUrl: './value-master-1.scss',
})
export class ValueMaster1 extends ValueMaster {
  override endpoint = 'value-master-1';

  /** 15 rows per page (options 5/10/15/20), as on UOM Master 1. */
  override rows = 15;

  // UI-only state
  showFormDialog = false;
  /** Row spacing of the "Existing Value Master" table: compact (small) by default, toggle for comfortable. */
  compactTable = true;

  /** Header "Add Value": start from a clean form, then open the dialog. */
  openAddDialog(form: NgForm): void {
    super.resetForm(form);
    this.showFormDialog = true;
  }

  /** Row "Edit": same as before (copy record, edit mode), shown in the dialog. */
  override editRecord(record: ValueModel): void {
    super.editRecord(record);
    this.showFormDialog = true;
  }

  /**
   * Same reset as before, and the dialog closes. The base class calls this after a successful
   * create/update, so a successful save closes the dialog; closing the dialog also calls it.
   */
  override resetForm(form: NgForm): void {
    super.resetForm(form);
    this.showFormDialog = false;
  }

  /** "Reset" button inside the dialog: same as the old Reset, the dialog stays open. */
  clearForm(form: NgForm): void {
    super.resetForm(form);
  }
}
