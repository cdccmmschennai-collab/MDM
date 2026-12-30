import { Component, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, Router } from '@angular/router';
import { Observable, from, of } from 'rxjs';
import { catchError, concatMap, map } from 'rxjs/operators';
import { TextareaModule } from 'primeng/textarea';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { RequestReview } from '../../shared/request-review/request-review';
import { NotificationService } from '../../services/notification-service';
import {
  ChangeRequestRow, Page, TlSummary, WorkflowService, editorLink, formatDateTime, statusSeverity,
} from '../../services/workflow.service';

type Tab = 'SUBMITTED' | 'PENDING_PM' | 'APPROVED' | 'REJECTED' | 'ALL';
type RequestFilter = Parameters<WorkflowService['tlRequests']>[0];

/**
 * TL Approvals: the material change requests submitted by the members of the team(s) the logged-in user leads.
 * There is one dashboard screen; the server returns only that TL's teams (Admins: every team, with a team
 * filter). A new TL has it as soon as the Admin sets them as a team's leader, and a new submission appears
 * here by itself (the page checks for new ones every POLL_MS while it is visible).
 *
 * The same screen is PM Approvals (route data stage 'pm'): the requests the TLs approved, waiting for the
 * Project Manager's final approval (every team).
 */
@Component({
  selector: 'app-tl-dashboard',
  imports: [SharedModule, RequestReview, TextareaModule],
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

  /** 'tl' = TL Approvals, 'pm' = PM Approvals */
  readonly stage: 'tl' | 'pm';
  /** the status this dashboard decides (its Pending tab) */
  readonly pendingStatus: Tab;
  tab: Tab;
  readonly tabs: { value: Tab; label: string }[];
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

  // TL Approvals: requests ticked in the list (only pending ones on the current page can be ticked)
  private selectedIds = new Set<number>();
  // bulk Approve / Reject dialog
  bulkOpen = false;
  bulkAction: 'approve' | 'reject' = 'approve';
  bulkRows: ChangeRequestRow[] = [];
  bulkRemarks = '';
  bulkBusy = false;
  bulkDone = 0;
  bulkFinished = false;
  bulkFailures: { row: ChangeRequestRow; message: string }[] = [];

  readonly severity = statusSeverity;
  readonly fmt = formatDateTime;

  constructor(private workflow: WorkflowService, private router: Router, route: ActivatedRoute,
              private notify: NotificationService) {
    this.stage = route.snapshot.data?.['stage'] === 'pm' ? 'pm' : 'tl';
    this.pendingStatus = this.stage === 'pm' ? 'PENDING_PM' : 'SUBMITTED';
    this.tab = this.pendingStatus;
    this.tabs = this.stage === 'pm'
      ? [
        { value: 'PENDING_PM', label: 'Pending' },
        { value: 'APPROVED', label: 'Approved' },
        { value: 'REJECTED', label: 'Rejected' },
        { value: 'ALL', label: 'All' },
      ]
      : [
        { value: 'SUBMITTED', label: 'Pending' },
        { value: 'PENDING_PM', label: 'With PM' },
        { value: 'APPROVED', label: 'Approved' },
        { value: 'REJECTED', label: 'Rejected' },
        { value: 'ALL', label: 'All' },
      ];
  }

  get title(): string {
    return this.stage === 'pm' ? 'PM Approvals' : 'TL Approvals';
  }

  private summaryCall(): Observable<TlSummary> {
    return this.stage === 'pm' ? this.workflow.pmSummary() : this.workflow.tlSummary();
  }

  private requestsCall(filter: RequestFilter): Observable<Page<ChangeRequestRow>> {
    return this.stage === 'pm' ? this.workflow.pmRequests(filter) : this.workflow.tlRequests(filter);
  }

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
    if (this.stage === 'pm') return 'All teams';
    const teams = this.summary?.teams ?? [];
    if (!teams.length) return '';
    return teams.length === 1 ? `${teams[0].code} – ${teams[0].name}` : teams.map(t => t.code).join(', ');
  }

  get multiTeam(): boolean {
    return (this.summary?.teams.length ?? 0) > 1;
  }

  loadSummary(first: boolean): void {
    this.summaryCall().subscribe({
      next: s => {
        const previous = this.seenLatest;
        this.summary = s;
        if (first || previous === null) {
          this.seenLatest = s.latest_submitted_at;
        } else if (s.latest_submitted_at && s.latest_submitted_at !== previous) {
          this.seenLatest = s.latest_submitted_at;
          // empty Pending list: just show them; otherwise offer a refresh (the list does not jump while reading)
          if (this.tab === this.pendingStatus && !this.rows.length) this.reload(); else this.newArrivals = true;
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
    this.requestsCall({
      status: this.tab, team: this.teamFilter, search: this.search.trim(), from: this.dateFrom, to: this.dateTo,
      page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize,
    }).subscribe({
      next: page => {
        this.rows = page.results; this.total = page.count; this.loading = false;
        // keep only the ticks that are still visible and pending: nothing off-screen is ever decided
        this.selectedIds = new Set(this.selectedRows.map(r => r.id));
      },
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

  // ---------- TL Approvals: approve / reject the ticked requests together ----------

  /** The checkbox column: TL Approvals only, on the tabs that can list pending requests. */
  get selectable(): boolean {
    return this.stage === 'tl' && (this.tab === this.pendingStatus || this.tab === 'ALL');
  }

  private get pendingRows(): ChangeRequestRow[] {
    return this.rows.filter(r => r.status === this.pendingStatus);
  }

  get selectedRows(): ChangeRequestRow[] {
    return this.pendingRows.filter(r => this.selectedIds.has(r.id));
  }

  get hasPending(): boolean {
    return this.pendingRows.length > 0;
  }

  get allSelected(): boolean {
    return this.hasPending && this.pendingRows.every(r => this.selectedIds.has(r.id));
  }

  isSelected(row: ChangeRequestRow): boolean {
    return this.selectedIds.has(row.id);
  }

  toggleRow(row: ChangeRequestRow, checked: boolean): void {
    if (checked) this.selectedIds.add(row.id); else this.selectedIds.delete(row.id);
  }

  toggleAll(checked: boolean): void {
    this.selectedIds = new Set(checked ? this.pendingRows.map(r => r.id) : []);
  }

  clearSelection(): void {
    this.selectedIds.clear();
  }

  openBulk(action: 'approve' | 'reject'): void {
    this.bulkRows = this.selectedRows;
    if (!this.bulkRows.length) return;
    this.bulkAction = action;
    this.bulkRemarks = '';
    this.bulkDone = 0;
    this.bulkFinished = false;
    this.bulkFailures = [];
    this.bulkOpen = true;
  }

  /**
   * Decides the requests one after another through the same API as the single Approve / Reject, so its checks
   * and history apply to each. One refused request does not stop the others: it is listed with its reason.
   * A record changed since its request started is never overwritten here (no force): review it on its own.
   */
  runBulk(): void {
    if (this.bulkBusy || this.bulkFinished) return;
    const action = this.bulkAction;
    const remarks = this.bulkRemarks.trim();
    if (action === 'reject' && !remarks) {
      this.notify.warn('Remarks required', 'Enter the reason for rejection so the employees can correct it.');
      return;
    }
    this.bulkBusy = true;
    from(this.bulkRows).pipe(
      concatMap(row => (action === 'approve'
        ? this.workflow.approve(row.id, remarks)
        : this.workflow.reject(row.id, remarks)
      ).pipe(
        map(() => null),
        catchError(err => of({ row, message: WorkflowService.message(err) })),
      )),
    ).subscribe({
      next: failure => {
        this.bulkDone++;
        if (failure) this.bulkFailures.push(failure);
      },
      complete: () => {
        this.bulkBusy = false;
        this.bulkFinished = true;
        const ok = this.bulkRows.length - this.bulkFailures.length;
        if (ok) {
          this.notify.success(action === 'approve' ? 'Approved' : 'Rejected', action === 'approve'
            ? `${ok} request(s) sent to the Project Manager for final approval.`
            : `${ok} request(s) returned to the employees.`);
        }
        if (!this.bulkFailures.length) this.bulkOpen = false;    // otherwise stay open and show the reasons
        this.onDecided();
      },
    });
  }

  /** Project 1101: the material itself with its files, view only while it waits, in its own header tab. */
  openMaterial(row: ChangeRequestRow): void {
    this.router.navigate(['/item-master-2', 'm' + row.project_material], { state: { show: row.project_material } });
  }

  openInEditor(row: ChangeRequestRow): void {
    const link = editorLink(row);
    if (link) this.router.navigate(link.commands, { queryParams: link.queryParams });
  }
}
