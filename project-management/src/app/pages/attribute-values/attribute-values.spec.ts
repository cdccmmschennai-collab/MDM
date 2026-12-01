import { ComponentFixture, TestBed } from '@angular/core/testing';

import { AttributeValues } from './attribute-values';

describe('AttributeValues', () => {
  let component: AttributeValues;
  let fixture: ComponentFixture<AttributeValues>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [AttributeValues]
    })
    .compileComponents();

    fixture = TestBed.createComponent(AttributeValues);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
