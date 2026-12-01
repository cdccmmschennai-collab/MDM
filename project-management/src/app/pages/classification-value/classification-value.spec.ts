import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ClassificationValue } from './classification-value';

describe('ClassificationValue', () => {
  let component: ClassificationValue;
  let fixture: ComponentFixture<ClassificationValue>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ClassificationValue]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ClassificationValue);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
