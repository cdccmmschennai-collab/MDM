import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ClassificationMaster } from './classification-master';

describe('ClassificationMaster', () => {
  let component: ClassificationMaster;
  let fixture: ComponentFixture<ClassificationMaster>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ClassificationMaster]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ClassificationMaster);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
