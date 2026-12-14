import { Component } from '@angular/core';
import { NgForm } from '@angular/forms';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { Uom } from '../uom/uom';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > UOM Master 1: the UOM Master screen (same records, behaviour and permissions) as a page of its own,
 * with its own route and role permissions, and its own layout: a header action bar
 * (Search, Add UOM, View Details, Mass Upload) with Add/Edit and View Details in dialogs.
 *
 * All CRUD, upload and export logic is inherited unchanged from Uom / BaseCrudComponent;
 * the members below only control which dialog is open.
 */
@Component({
  selector: 'app-uom-master-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm],
  templateUrl: './uom-master-1.html',
  styleUrl: './uom-master-1.scss',
})
export class UomMaster1 extends Uom {
  override endpoint = 'uom-master-1';
  override pageTitle = 'UOM Master 1';

  // UI-only state
  showFormDialog = false;
  showDetailsDialog = false;
  selectedRecord: UomMaster | null = null;
  searchText = '';
  /** Row spacing of the "Existing UOM" table: compact (small) by default, toggle for comfortable. */
  compactTable = true;

  /** Header "Add UOM": start from a clean form, then open the dialog. */
  openAddDialog(form: NgForm): void {
    super.resetForm(form);
    this.showFormDialog = true;
  }

  /** Row / details "Edit": same as before (copy record, edit mode), shown in the dialog. */
  override editRecord(record: UomMaster): void {
    super.editRecord(record);
    this.showDetailsDialog = false;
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

  /** True while the selected row still exists in the list (e.g. not deleted since it was selected). */
  get hasSelection(): boolean {
    const sel = this.selectedRecord;
    return !!sel && this.pageData.some(r => r.id === sel.id);
  }

  /** "View Details": the given row, or the row selected in the table. */
  viewDetails(record?: UomMaster): void {
    if (record) this.selectedRecord = record;
    if (!this.hasSelection) {
      this.notify.warn('No UOM selected', 'Click a row in the table first, then use View Details.');
      return;
    }
    // use the latest copy from the list (it is reloaded after every save)
    this.selectedRecord = this.pageData.find(r => r.id === this.selectedRecord!.id)!;
    this.showDetailsDialog = true;
  }
}
