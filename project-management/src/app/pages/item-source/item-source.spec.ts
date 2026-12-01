import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ItemSource } from './item-source';

describe('ItemSource', () => {
  let component: ItemSource;
  let fixture: ComponentFixture<ItemSource>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ItemSource]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ItemSource);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
