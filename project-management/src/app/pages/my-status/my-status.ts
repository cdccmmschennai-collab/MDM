import { Component, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { MyWorkSummary, WorkflowService } from '../../services/workflow.service';
import { MyStatusTracker } from './my-status-tracker';

/** My Status (My Work): the counts of all the user's own requests by status. */
@Component({
  selector: 'app-my-status',
  imports: [SharedModule, RouterLink, MyStatusTracker],
  templateUrl: './my-status.html',
  styleUrls: ['../../shared/_my-work-page.scss', './my-status.scss'],
})
export class MyStatus implements OnInit {
  summary: MyWorkSummary | null = null;
  loading = true;

  readonly cards: { label: string; tone: string; hint: string; count: (s: MyWorkSummary) => number }[] = [
    { label: 'Total Materials', tone: 'total', hint: 'All your requests', count: s => s.total },
    { label: 'Completed', tone: 'completed', hint: 'Approved', count: s => s.completed },
    { label: 'Draft', tone: 'draft', hint: 'Saved, not submitted', count: s => s.drafts },
    { label: 'Submitted', tone: 'submitted', hint: 'Waiting for approval', count: s => s.submitted },
    { label: 'Returned', tone: 'returned', hint: 'To be corrected', count: s => s.returned },
  ];

  constructor(private workflow: WorkflowService) {}

  ngOnInit(): void {
    this.workflow.myWorkSummary().subscribe({
      next: s => { this.summary = s; this.loading = false; },
      error: () => this.loading = false,          // the counts show "–"
    });
  }
}
