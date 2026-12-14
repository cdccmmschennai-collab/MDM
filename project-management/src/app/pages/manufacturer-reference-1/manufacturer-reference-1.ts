import { Component } from '@angular/core';
import { NgForm } from '@angular/forms';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ManufacturerReference } from '../manufacturer-reference/manufacturer-reference';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Manufacturer Reference 1: the Manufacturer Reference screen (same records, behaviour and permissions)
 * as a page of its own, with its own route and role permissions, and the UOM Master 1 layout: a header action bar
 * (Search, Add Manufacturer Reference, Mass Upload, Export All) and the Add/Edit form in a dialog.
 *
 * Everything else is inherited unchanged from ManufacturerReference / BasePageCurdComponent: server-side paging
 * (lazy table), server-side search (Enter / Search button), the manufacturer dropdown (loaded from
 * Manufacturer Details), create / update / delete, upload and export.
 */
@Component({
  selector: 'app-manufacturer-reference-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm],
  templateUrl: './manufacturer-reference-1.html',
  styleUrl: './manufacturer-reference-1.scss',
})
export class ManufacturerReference1 extends ManufacturerReference {
  override endpoint = 'manufacturer-reference-1';

  /** 15 rows per page by default (options 5/10/15/20/50), as on UOM Master 1. */
  override rows = 15;

  // UI-only state
  showFormDialog = false;
  /** Row spacing of the "Existing Manufacturer Reference" table: compact (small) by default, toggle for comfortable. */
  compactTable = true;

  /**
   * The shared base version always assumes 50 rows per page; use the selected page size instead
   * (same approach as Item Source 1 / Value Master). Paging is still done on the server.
   */
  override loadLazy(event: any): void {
    this.rows = event.rows || this.rows;
    this.loadData(Math.floor((event.first || 0) / this.rows) + 1);
  }

  /** Header "Add Manufacturer Reference": start from a clean form, then open the dialog. */
  openAddDialog(form: NgForm): void {
    super.resetForm(form);
    this.showFormDialog = true;
  }

  /** Row "Edit": same as before (copy record, edit mode), shown in the dialog. */
  override editRecord(record: ManufacturerReferenceDetailsModel): void {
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
