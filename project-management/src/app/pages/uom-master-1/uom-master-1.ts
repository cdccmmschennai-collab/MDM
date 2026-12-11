import { Component } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { Uom } from '../uom/uom';

/**
 * Master 1 > UOM Master 1: the UOM Master screen (same layout, behaviour and records) as a page of its own,
 * with its own route and role permissions.
 */
@Component({
  selector: 'app-uom-master-1',
  imports: [SharedModule, ImportExcel],
  templateUrl: '../uom/uom.html',
  styleUrl: '../uom/uom.scss',
})
export class UomMaster1 extends Uom {
  override endpoint = 'uom-master-1';
  override pageTitle = 'UOM Master 1';
}
