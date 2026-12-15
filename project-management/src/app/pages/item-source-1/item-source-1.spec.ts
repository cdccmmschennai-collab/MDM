import { ComponentFixture, TestBed } from '@angular/core/testing';
import { provideHttpClient } from '@angular/common/http';
import { HttpTestingController, provideHttpClientTesting } from '@angular/common/http/testing';
import { provideRouter } from '@angular/router';
import { ConfirmationService, MessageService } from 'primeng/api';

import { ItemSource1 } from './item-source-1';

const record = (id: number) => ({
  id, material_code: `500${id}`, short_desc: `ITEM ${id}`, uom_code: 'EA', discipline_discipline: 'MECHANICAL',
  material_group_description: 'VALVES', classification_template: '1001', company_code: '1000',
  basic_text: `BASIC ${id}`, inspection_text: '', internal_comments: null, po_text: `PO ${id}\nLINE 2`,
});

describe('ItemSource1', () => {
  let component: ItemSource1;
  let fixture: ComponentFixture<ItemSource1>;
  let http: HttpTestingController;
  const el = () => fixture.nativeElement as HTMLElement;
  const texts = (selector: string) => Array.from(el().querySelectorAll(selector)).map(e => e.textContent!.trim());

  /** Answer every pending list request with these records. */
  const answer = (...ids: number[]) => {
    http.match(r => r.url.includes('item-source-1'))
      .forEach(r => r.flush({ count: 30, next: null, previous: null, results: ids.map(record) }));
    fixture.detectChanges();
  };
  const toggle = (row: number) => {
    (el().querySelectorAll('button.is1-toggle')[row] as HTMLElement).click();
    fixture.detectChanges();
  };

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ItemSource1],
      providers: [provideHttpClient(), provideHttpClientTesting(), provideRouter([]), ConfirmationService, MessageService],
    }).compileComponents();
    http = TestBed.inject(HttpTestingController);
    fixture = TestBed.createComponent(ItemSource1);
    component = fixture.componentInstance;
    fixture.detectChanges();
    answer(1, 2);
  });

  it('shows only the seven columns, after the expand column', () => {
    expect(texts('.is1-table thead th')).toEqual(['', 'Material Code', 'Short Description', 'UOM Code', 'Discipline',
      'Material Group Description', 'Template ID', 'Company Code']);
    expect(texts('.is1-table tbody tr:first-child td')).toEqual(['', '5001', 'ITEM 1', 'EA', 'MECHANICAL', 'VALVES',
      '1001', '1000']);
    expect(el().querySelector('.is1-detail-row')).toBeNull();
  });

  it('opens and closes the four texts of the clicked material only', () => {
    toggle(1);
    expect(texts('.is1-detail-row p-tab')).toEqual(['Basic Text', 'Inspection Text', 'Internal Comments', 'PO Text']);
    const boxes = texts('.is1-detail-row .is1-text-box');
    expect(boxes).toEqual(['BASIC 2', 'No Inspection Text for this material.', 'No Internal Comments for this material.',
      'PO 2\nLINE 2']);
    expect(el().querySelectorAll('.is1-text-dot').length).toBe(2);   // only tabs that have text
    toggle(1);
    expect(el().querySelector('.is1-detail-row')).toBeNull();
  });

  it('closes open rows when another page is loaded', () => {
    toggle(0);
    component.loadLazy({ first: 15, rows: 15 });
    answer(1, 3);
    expect(el().querySelector('.is1-detail-row')).toBeNull();
    toggle(0);   // still opens with one click
    expect(el().querySelectorAll('.is1-detail-row').length).toBe(1);
  });
});
