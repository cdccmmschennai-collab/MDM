import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ImportExcel } from './import-excel';

describe('ImportExcel', () => {
  let component: ImportExcel;
  let fixture: ComponentFixture<ImportExcel>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ImportExcel]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ImportExcel);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
