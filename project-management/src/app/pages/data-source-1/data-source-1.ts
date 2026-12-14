import { Component } from '@angular/core';
import { NgForm } from '@angular/forms';
import { SharedModule } from '../../shared/shared-module';
import { DataSource } from '../data-source/data-source';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Data Source 1: the Data Source screen (same records, behaviour and permissions) as a page
 * of its own, with its own route and role permissions, and the UOM Master 1 layout: a header action bar
 * (Search, Add Data Source) and the Add/Edit form in a dialog. Import and Export are switched off on
 * the original Data Source page, so they are not offered here either.
 *
 * All CRUD, upload and export logic is inherited unchanged from DataSource / BaseCrudComponent;
 * the members below only control the dialog, the search box and the row spacing.
 */
@Component({
  selector: 'app-data-source-1',
  imports: [SharedModule, Master1DeleteConfirm],
  templateUrl: './data-source-1.html',
  styleUrl: './data-source-1.scss',
})
export class DataSource1 extends DataSource {
  override endpoint = 'data-source-1';

  // UI-only state
  showFormDialog = false;
  searchText = '';
  /** Row spacing of the "Existing Data Source Value" table: compact (small) by default, toggle for comfortable. */
  compactTable = true;

  /** Header "Add Data Source": start from a clean form, then open the dialog. */
  openAddDialog(form: NgForm): void {
    super.resetForm(form);
    this.showFormDialog = true;
  }

  /** Row "Edit": same as before (copy record, edit mode), shown in the dialog. */
  override editRecord(record: DatasourceMaster): void {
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
