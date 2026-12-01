import { ComponentFixture, TestBed } from '@angular/core/testing';

import { Modifer } from './modifer';

describe('Modifer', () => {
  let component: Modifer;
  let fixture: ComponentFixture<Modifer>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [Modifer]
    })
    .compileComponents();

    fixture = TestBed.createComponent(Modifer);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
