import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ValueMaster } from './value-master';

describe('ValueMaster', () => {
  let component: ValueMaster;
  let fixture: ComponentFixture<ValueMaster>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ValueMaster]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ValueMaster);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
