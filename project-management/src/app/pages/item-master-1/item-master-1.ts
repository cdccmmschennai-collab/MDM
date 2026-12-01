import { Component } from '@angular/core';
import { ProgressSpinner } from 'primeng/progressspinner';
import { SharedModule } from '../../shared/shared-module';
import { ItemMaster } from '../item-master/item-master';

/**
 * Item Master 1: same logic as Item Master (inherited unchanged), single-table layout.
 * Each section shows one editable table/box pre-filled with Existing data (or the saved
 * Enriched data); Save stores everything under Enriched only (saveEnrichedData -> im-dropdown).
 */
@Component({
  selector: 'app-item-master-1',
  imports: [SharedModule, ProgressSpinner],
  templateUrl: './item-master-1.html',
  styleUrl: '../item-master/item-master.scss',
})
export class ItemMaster1 extends ItemMaster {}
