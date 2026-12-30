import { Component, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { MY_STATUS_LABEL, MyWorkSummary, WorkflowService, statusSeverity } from '../../services/workflow.service';
import { MaterialRow, ProjectMaterialService } from '../../services/project-material.service';

/** Project 1101 > My Status: as in Project 1100, the counts of all the user's own materials by status and, below them,
 *  every submitted one with its current status. */
@Component({
  selector: 'app-project-my-status',
  imports: [SharedModule, RouterLink],
  templateUrl: './project-my-status.html',
  styleUrls: ['../../shared/_my-work-page.scss', '../my-status/my-status.scss'],
  styles: '@media (min-width: 992px) { .ms-cards { grid-template-columns: repeat(6, minmax(0, 1fr)); } }',
})
export class ProjectMyStatus implements OnInit {
  summary: MyWorkSummary | null = null;
  loading = true;

  rows: MaterialRow[] = [];
  total = 0;
  first = 0;
  pageSize = 25;
  rowsLoading = true;
  rowsFailed = false;

  /** tone: colour class of my-status.scss */
  readonly cards: { label: string; tone: string; hint: string; count: (s: MyWorkSummary) => number }[] = [
    { label: 'Total Materials', tone: 'total', hint: 'All your materials', count: s => s.total },
    { label: 'Completed', tone: 'completed', hint: 'Approved', count: s => s.completed },
    { label: 'Draft', tone: 'draft', hint: 'Saved, not submitted', count: s => s.drafts },
    { label: 'Submitted', tone: 'submitted', hint: 'Waiting for approval', count: s => s.submitted },
    { label: 'Returned', tone: 'returned', hint: 'To be corrected', count: s => s.returned },
    { label: 'Deleted', tone: 'total', hint: 'Drafts you deleted', count: s => s.deleted ?? 0 },
  ];

  readonly statusLabel = MY_STATUS_LABEL;
  readonly severity = statusSeverity;

  constructor(private workflow: WorkflowService, private service: ProjectMaterialService, private errors: ErrorHandlerService) {}

  ngOnInit(): void {
    this.workflow.myWorkSummary().subscribe({
      next: s => { this.summary = s; this.loading = false; },
      error: () => this.loading = false,          // the counts show "–"
    });
  }

  load(event: { first?: number | null; rows?: number | null }): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.rowsLoading = true;
    this.service.list('submitted', this.first / this.pageSize + 1, this.pageSize).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.rowsLoading = this.rowsFailed = false; },
      error: err => { this.rowsLoading = false; this.rowsFailed = true; this.errors.handle(err, 'Load Failed'); },
    });
  }

  isReturned(row: MaterialRow): boolean {
    return row.status_code === 'REJECTED';
  }
}
