import { Component } from '@angular/core';
import { TabsModule } from 'primeng/tabs';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ItemSource } from '../item-source/item-source';
import { Master1DeleteConfirm } from '../../shared/master1-delete-confirm/master1-delete-confirm';

/**
 * Master 1 > Client Source Data (route item-source-1): the Item Source screen (same records, behaviour and permissions) as a page of its own,
 * with its own route and role permissions, and the UOM Master 1 layout: a header action bar
 * (Search, Mass Upload, Export All, Delete All) above the records table.
 *
 * Everything else is inherited unchanged from ItemSource / BasePageCurdComponent: server-side paging
 * (lazy table, 12 per page by default), server-side search (Enter / Search button), Delete All, upload, export and
 * permissions. Item Source has no Add/Edit form, so this page has none either.
 *
 * The four long texts are not table columns here: the ">" icon of a row opens them below it.
 */
@Component({
  selector: 'app-item-source-1',
  imports: [SharedModule, ImportExcel, Master1DeleteConfirm, TabsModule],
  templateUrl: './item-source-1.html',
  styleUrl: './item-source-1.scss',
})
export class ItemSource1 extends ItemSource {
  override endpoint = 'item-source-1';

  /** 12 rows per page by default (options 5/10/12/15/20/50), as on UOM Master 1. */
  override rows = 12;

  // UI-only state
  /** Row spacing of the "Client Source Data" table: compact (small) by default, toggle for comfortable. */
  compactTable = true;

  /** Tabs of an expanded row, in display order. */
  readonly textTabs: { key: 'basic_text' | 'inspection_text' | 'internal_comments' | 'po_text'; label: string }[] = [
    { key: 'basic_text', label: 'Basic Text' },
    { key: 'inspection_text', label: 'Inspection Text' },
    { key: 'internal_comments', label: 'Internal Comments' },
    { key: 'po_text', label: 'PO Text' },
  ];
  /** Same limit as the database columns (ItemSource texts). */
  readonly TEXT_LIMIT = 4000;
  /** Open rows, by record id. */
  expandedRows: { [id: string]: boolean } = {};

  /** Same load as before; every new page or search starts with all rows closed. */
  override loadData(page: number = 1): void {
    this.expandedRows = {};
    super.loadData(page);
  }

  /**
   * The shared base version always assumes 50 rows per page; use the selected page size instead
   * (same approach as Value Master). Paging is still done on the server.
   */
  override loadLazy(event: any): void {
    this.rows = event.rows || this.rows;
    this.loadData(Math.floor((event.first || 0) / this.rows) + 1);
  }
}
