import { Component } from '@angular/core';
import { NgForm } from '@angular/forms';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { Modifer } from '../modifer/modifer';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Modifier Master 1: the Modifier Master screen (same records, behaviour and permissions) as a page of its own,
 * with its own route and role permissions, and the UOM Master 1 layout: a header action bar
 * (Search, Add Modifier, Mass Upload, Export All) and the Add/Edit form in a dialog.
 *
 * All CRUD, upload and export logic is inherited unchanged from Modifer (Modifier Master) / BaseCrudComponent;
 * the members below only control the dialog, the search box and the row spacing.
 */
@Component({
  selector: 'app-modifier-master-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm],
  templateUrl: './modifier-master-1.html',
  styleUrl: './modifier-master-1.scss',
})
export class ModifierMaster1 extends Modifer {
  override endpoint = 'modifier-master-1';

  // UI-only state
  showFormDialog = false;
  searchText = '';
  /** Row spacing of the "Existing Modifier" table: compact (small) by default, toggle for comfortable. */
  compactTable = true;

  /** Header "Add Modifier": start from a clean form, then open the dialog. */
  openAddDialog(form: NgForm): void {
    super.resetForm(form);
    this.showFormDialog = true;
  }

  /** Row "Edit": same as before (copy record, edit mode), shown in the dialog. */
  override editRecord(record: ModifierMaster): void {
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
