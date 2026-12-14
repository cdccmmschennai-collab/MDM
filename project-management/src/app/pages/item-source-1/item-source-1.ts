import { Component } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ItemSource } from '../item-source/item-source';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Item Source 1: the Item Source screen (same records, behaviour and permissions) as a page of its own,
 * with its own route and role permissions, and the UOM Master 1 layout: a header action bar
 * (Search, Mass Upload, Export All, Delete All) above the records table.
 *
 * Everything else is inherited unchanged from ItemSource / BasePageCurdComponent: server-side paging
 * (lazy table, 15 per page by default), server-side search (Enter / Search button), Delete All, upload, export and
 * permissions. Item Source has no Add/Edit form, so this page has none either.
 */
@Component({
  selector: 'app-item-source-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm],
  templateUrl: './item-source-1.html',
  styleUrl: './item-source-1.scss',
})
export class ItemSource1 extends ItemSource {
  override endpoint = 'item-source-1';

  /** 15 rows per page by default (options 5/10/15/20/50), as on UOM Master 1. */
  override rows = 15;

  // UI-only state
  /** Row spacing of the "Existing Item Source" table: compact (small) by default, toggle for comfortable. */
  compactTable = true;

  /**
   * The shared base version always assumes 50 rows per page; use the selected page size instead
   * (same approach as Value Master). Paging is still done on the server.
   */
  override loadLazy(event: any): void {
    this.rows = event.rows || this.rows;
    this.loadData(Math.floor((event.first || 0) / this.rows) + 1);
  }
}
