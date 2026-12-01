import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ItemAdvancedSearch } from './item-advanced-search';

describe('ItemAdvancedSearch', () => {
  let component: ItemAdvancedSearch;
  let fixture: ComponentFixture<ItemAdvancedSearch>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ItemAdvancedSearch]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ItemAdvancedSearch);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
