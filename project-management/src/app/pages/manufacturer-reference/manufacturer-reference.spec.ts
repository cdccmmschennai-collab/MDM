import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ManufacturerReference } from './manufacturer-reference';

describe('ManufacturerReference', () => {
  let component: ManufacturerReference;
  let fixture: ComponentFixture<ManufacturerReference>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ManufacturerReference]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ManufacturerReference);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
