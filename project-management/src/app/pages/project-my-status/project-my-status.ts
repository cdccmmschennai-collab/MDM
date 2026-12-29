import { Component, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { MaterialRow, MaterialSummary, ProjectMaterialService } from '../../services/project-material.service';

/** Project 1101 > My Status: the counts of all the user's own materials, below them those with a Material Code;
 *  look of My Status of Project 1100. */
@Component({
  selector: 'app-project-my-status',
  imports: [SharedModule, RouterLink],
  templateUrl: './project-my-status.html',
  styleUrls: ['../../shared/_my-work-page.scss', '../my-status/my-status.scss'],
  styles: '@media (min-width: 992px) { .ms-cards { grid-template-columns: repeat(4, minmax(0, 1fr)); } }',
})
export class ProjectMyStatus implements OnInit {
  summary: MaterialSummary | null = null;
  loading = true;

  rows: MaterialRow[] = [];
  total = 0;
  first = 0;
  pageSize = 25;
  rowsLoading = true;
  rowsFailed = false;

  /** tone: colour class of my-status.scss (returned = red) */
  readonly cards: { label: string; tone: string; hint: string; count: keyof MaterialSummary }[] = [
    { label: 'Total Materials', tone: 'total', hint: 'Draft, Submitted and Deleted', count: 'total' },
    { label: 'Draft', tone: 'draft', hint: 'Saved, not submitted', count: 'draft' },
    { label: 'Submitted', tone: 'submitted', hint: 'With a Material Code', count: 'submitted' },
    { label: 'Deleted', tone: 'returned', hint: 'Drafts you deleted', count: 'deleted' },
  ];

  constructor(private service: ProjectMaterialService, private errors: ErrorHandlerService) {}

  ngOnInit(): void {
    this.service.summary().subscribe({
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
}
