import { Component, OnDestroy, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { RequestReview } from '../../shared/request-review/request-review';
import {
  ChangeRequestRow, TlSummary, WorkflowService, editorLink, formatDateTime, statusSeverity,
} from '../../services/workflow.service';

type Tab = 'SUBMITTED' | 'APPROVED' | 'REJECTED' | 'ALL';

/**
 * TL Approvals: the material change requests submitted by the members of the team(s) the logged-in user leads.
 * There is one dashboard screen; the server returns only that TL's teams (Admins: every team, with a team
 * filter). A new TL has it as soon as the Admin sets them as a team's leader, and a new submission appears
 * here by itself (the page checks for new ones every POLL_MS while it is visible).
 */
@Component({
  selector: 'app-tl-dashboard',
  imports: [SharedModule, RequestReview],
  templateUrl: './tl-dashboard.html',
  styleUrl: './tl-dashboard.scss',
})
export class TlDashboard implements OnInit, OnDestroy {
  static readonly POLL_MS = 45000;

  summary: TlSummary | null = null;
  rows: ChangeRequestRow[] = [];
  total = 0;
  loading = false;
  error: string | null = null;

  tab: Tab = 'SUBMITTED';
  readonly tabs: { value: Tab; label: string }[] = [
    { value: 'SUBMITTED', label: 'Pending' },
    { value: 'APPROVED', label: 'Approved' },
    { value: 'REJECTED', label: 'Rejected' },
    { value: 'ALL', label: 'All' },
  ];
  teamFilter: number | null = null;
  search = '';
  dateFrom = '';
  dateTo = '';
  first = 0;
  pageSize = 25;

  /** new submissions arrived since the list was loaded */
  newArrivals = false;
  private seenLatest: string | null = null;
  private timer: any = null;

  // review dialog
  reviewOpen = false;
  reviewId: number | null = null;
  reviewAction: 'approve' | 'reject' | null = null;

  readonly severity = statusSeverity;
  readonly fmt = formatDateTime;

  constructor(private workflow: WorkflowService, private router: Router) {}

  ngOnInit(): void {
    this.loadSummary(true);
    this.timer = setInterval(() => {
      if (document.visibilityState === 'visible') this.loadSummary(false);
    }, TlDashboard.POLL_MS);
  }

  ngOnDestroy(): void {
    if (this.timer) clearInterval(this.timer);
  }

  get teamLabel(): string {
    const teams = this.summary?.teams ?? [];
    if (!teams.length) return '';
    return teams.length === 1 ? `${teams[0].code} – ${teams[0].name}` : teams.map(t => t.code).join(', ');
  }

  get multiTeam(): boolean {
    return (this.summary?.teams.length ?? 0) > 1;
  }

  loadSummary(first: boolean): void {
    this.workflow.tlSummary().subscribe({
      next: s => {
        const previous = this.seenLatest;
        this.summary = s;
        if (first || previous === null) {
          this.seenLatest = s.latest_submitted_at;
        } else if (s.latest_submitted_at && s.latest_submitted_at !== previous) {
          this.seenLatest = s.latest_submitted_at;
          // empty Pending list: just show them; otherwise offer a refresh (the list does not jump while reading)
          if (this.tab === 'SUBMITTED' && !this.rows.length) this.reload(); else this.newArrivals = true;
        }
      },
      error: err => { if (first) this.error = WorkflowService.message(err, 'Could not load the dashboard.'); },
    });
  }

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.loadRows();
  }

  loadRows(): void {
    this.loading = true;
    this.workflow.tlRequests({
      status: this.tab, team: this.teamFilter, search: this.search.trim(), from: this.dateFrom, to: this.dateTo,
      page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize,
    }).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = false; },
      error: err => { this.loading = false; this.error = WorkflowService.message(err, 'Could not load requests.'); },
    });
  }

  reload(): void {
    this.newArrivals = false;
    this.first = 0;
    this.loadRows();
    this.loadSummary(false);
  }

  selectTab(tab: Tab): void {
    if (this.tab === tab) return;
    this.tab = tab;
    this.reload();
  }

  clearFilters(): void {
    this.search = '';
    this.dateFrom = '';
    this.dateTo = '';
    this.teamFilter = null;
    this.reload();
  }

  open(row: ChangeRequestRow, action: 'approve' | 'reject' | null = null): void {
    this.reviewId = row.id;
    this.reviewAction = action;
    this.reviewOpen = true;
  }

  onDecided(): void {
    this.loadRows();
    this.loadSummary(false);
  }

  openInEditor(row: ChangeRequestRow): void {
    const link = editorLink(row);
    if (link) this.router.navigate(link.commands, { queryParams: link.queryParams });
  }
}
