import { ComponentFixture, TestBed } from '@angular/core/testing';

import { MaterialGroup } from './material-group';

describe('MaterialGroup', () => {
  let component: MaterialGroup;
  let fixture: ComponentFixture<MaterialGroup>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MaterialGroup]
    })
    .compileComponents();

    fixture = TestBed.createComponent(MaterialGroup);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
