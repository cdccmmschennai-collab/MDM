import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ManufacturerProfile } from './manufacturer-profile';

describe('ManufacturerProfile', () => {
  let component: ManufacturerProfile;
  let fixture: ComponentFixture<ManufacturerProfile>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ManufacturerProfile]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ManufacturerProfile);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
