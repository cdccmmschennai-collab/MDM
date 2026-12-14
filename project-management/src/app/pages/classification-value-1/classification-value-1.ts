import { Component } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ClassificationValue } from '../classification-value/classification-value';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Classification Value 1: the Classification Value screen (same records, behaviour and permissions)
 * as a page of its own, with its own route and role permissions, and the UOM Master 1 layout: a header
 * action bar (Reset, Mass Upload, Export All, Delete All), a "Select Material" box (Noun, Modifier 1-3,
 * Material Code) and an "Attributes" box for the selected material.
 *
 * Everything else is inherited unchanged from ClassificationValue: the cascading dropdowns, the attribute
 * lookup, Reset, Delete All, upload and export. Classification Value has no Add/Edit form, so this page has none either.
 */
@Component({
  selector: 'app-classification-value-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm],
  templateUrl: './classification-value-1.html',
  styleUrl: './classification-value-1.scss',
})
export class ClassificationValue1 extends ClassificationValue {
  override endpoint = 'classification-value-1';

  // UI-only state
  /** Row spacing of the "Attributes" table: comfortable (full text) by default, toggle for compact. */
  compactTable = false;
}
