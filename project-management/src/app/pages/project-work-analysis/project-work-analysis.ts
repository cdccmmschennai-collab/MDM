import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { AnalysisCategory } from '../../services/workflow.service';
import { WorkAnalysisPage } from '../work-analysis/work-analysis';

/** What the containers mean in Project 1101, where no client data is received (ex3/workflow/project_work.py). */
const TEXT: Record<AnalysisCategory, Partial<WorkAnalysisPage['text']>> = {
  'missing-attributes': {
    rule: 'Your materials where any attribute of the class, mandatory or optional, is empty or a placeholder such as "---".',
    empty: 'No materials with missing attributes.',
  },
  'unchanged-submissions': {
    rule: 'Materials you submitted again, after a return or an approval, exactly as they were submitted before.',
    empty: 'No materials submitted again unchanged.',
  },
  'basic-text': {
    rule: 'Materials you submitted with a Basic Text. Each material counts once.',
    empty: 'No materials submitted with a Basic Text.',
  },
  'mandatory-pending': {
    rule: 'Your materials that are partly filled in, but still miss a mandatory attribute.',
    empty: 'No materials with mandatory attributes pending.',
  },
};

/** Project 1101 > Production Analysis: the four pages of Project 1100 with this project's materials. */
@Component({
  selector: 'app-project-work-analysis',
  imports: [SharedModule, RouterLink],
  templateUrl: '../work-analysis/work-analysis.html',
  styleUrls: ['../../shared/_my-work-page.scss', '../daily-production/daily-production.scss', '../work-analysis/work-analysis.scss'],
})
export class ProjectWorkAnalysis extends WorkAnalysisPage {
  override ngOnInit(): void {
    super.ngOnInit();
    this.text = { ...this.text, ...TEXT[this.category] };
  }
}
