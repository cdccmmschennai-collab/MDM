import { Component } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ClassificationMaster } from '../classification-master/classification-master';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Classification Master 1: the Classification Master screen (same records, behaviour and permissions)
 * as a page of its own, with its own route and role permissions, and the UOM Master 1 layout: a header
 * action bar (Reset, Mass Upload, Export All, Delete All), a "Select Classification" box (Noun, Modifier 1-3)
 * and an "Attributes" box for the matching template.
 *
 * Everything else is inherited unchanged from ClassificationMaster: the cascading dropdowns, the template
 * lookup, Reset, Delete All, upload and export. Classification Master has no Add/Edit form, so this page has none either.
 */
@Component({
  selector: 'app-classification-master-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm],
  templateUrl: './classification-master-1.html',
  styleUrl: './classification-master-1.scss',
})
export class ClassificationMaster1 extends ClassificationMaster {
  override endpoint = 'classification-master-1';

  // UI-only state
  /** Row spacing of the "Attributes" table: comfortable (full text) by default, toggle for compact. */
  compactTable = false;
}
