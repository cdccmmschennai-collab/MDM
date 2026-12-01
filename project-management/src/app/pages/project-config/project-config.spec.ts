import { ComponentFixture, TestBed } from '@angular/core/testing';

import { ProjectConfig } from './project-config';

describe('ProjectConfig', () => {
  let component: ProjectConfig;
  let fixture: ComponentFixture<ProjectConfig>;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [ProjectConfig]
    })
    .compileComponents();

    fixture = TestBed.createComponent(ProjectConfig);
    component = fixture.componentInstance;
    fixture.detectChanges();
  });

  it('should create', () => {
    expect(component).toBeTruthy();
  });
});
