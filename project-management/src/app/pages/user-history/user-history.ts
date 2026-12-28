import { Component, OnDestroy } from '@angular/core';
import { TableLazyLoadEvent } from 'primeng/table';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { NotificationService } from '../../services/notification-service';
import { UserHistoryDetail, UserHistoryRow, WorkflowService, formatDateTime } from '../../services/workflow.service';

/**
 * User History (Workflow > Audit & History): per user and day the login / logout, daily target, completed and pending
 * work, working hours and activities. Admin: every user; Project Manager: all teams; Team Leader: their team.
 */
@Component({
  selector: 'app-user-history',
  imports: [SharedModule],
  templateUrl: './user-history.html',
  // Workflow History's own stylesheet first, so both screens look the same
  styleUrls: ['../workflow-history/workflow-history.scss', './user-history.scss'],
})
export class UserHistory implements OnDestroy {
  rows: UserHistoryRow[] = [];
  total = 0;
  loading = false;
  first = 0;
  pageSize = 50;

  users: { id: number; name: string }[] = [];
  user: number | null = null;
  target: string | null = null;
  dateFrom = UserHistory.isoDate(-30);
  dateTo = UserHistory.isoDate(0);

  readonly targets = [
    { value: 'completed', label: 'Completed' },
    { value: 'not_completed', label: 'Not completed' },
  ];

  detail: UserHistoryDetail | null = null;
  detailOpen = false;

  // Set Targets dialog (admins and Team Leaders)
  canSetTargets = false;
  targetsOpen = false;
  targetUsers: { id: number; label: string }[] = [];
  chosenUsers: number[] = [];
  newTarget: number | null = null;
  targetFrom = '';
  today = '';
  savingTargets = false;

  readonly fmt = formatDateTime;
  private request?: Subscription;
  private detailRequest?: Subscription;

  constructor(private workflow: WorkflowService, private notify: NotificationService) {}

  ngOnDestroy(): void {
    this.request?.unsubscribe();
    this.detailRequest?.unsubscribe();
  }

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.load();
  }

  load(): void {
    this.request?.unsubscribe();      // a slow answer for the previous filter must not replace this one
    this.loading = true;
    this.request = this.workflow.userHistory({
      user: this.user, target: this.target, from: this.dateFrom, to: this.dateTo,
      page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize,
    }).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.users = page.users; this.canSetTargets = page.can_set_targets; this.loading = false; },
      error: err => { this.loading = false; this.notify.error('Load failed', WorkflowService.message(err)); },
    });
  }

  search(): void {
    this.first = 0;
    this.load();
  }

  reset(): void {
    this.user = this.target = null;
    this.dateFrom = UserHistory.isoDate(-30);
    this.dateTo = UserHistory.isoDate(0);
    this.search();
  }

  view(row: UserHistoryRow): void {
    this.detailRequest?.unsubscribe();
    this.detailRequest = this.workflow.userHistoryDetail(row.user_id, row.date).subscribe({
      next: d => { this.detail = d; this.detailOpen = true; },
      error: err => this.notify.error('Load failed', WorkflowService.message(err)),
    });
  }

  openTargets(): void {
    this.workflow.userTargets().subscribe({
      next: t => {
        this.targetUsers = t.users.map(u => ({ id: u.id, label: `${u.name} (today: ${u.target})` }));
        this.today = this.targetFrom = t.today;
        this.chosenUsers = [];
        this.newTarget = null;
        this.targetsOpen = true;
      },
      error: err => this.notify.error('Load failed', WorkflowService.message(err)),
    });
  }

  get targetsValid(): boolean {
    return this.chosenUsers.length > 0 && Number.isInteger(this.newTarget) && this.newTarget! >= 1
      && this.newTarget! <= 9999 && !!this.targetFrom && this.targetFrom >= this.today;
  }

  saveTargets(): void {
    if (!this.targetsValid || this.savingTargets) return;
    this.savingTargets = true;
    this.workflow.setUserTargets(this.chosenUsers, this.newTarget!, this.targetFrom).subscribe({
      next: r => {
        this.savingTargets = false;
        this.targetsOpen = false;
        this.notify.success('Daily target saved', `${r.updated} user(s) updated.`);
        this.load();
      },
      error: err => { this.savingTargets = false; this.notify.error('Save failed', WorkflowService.message(err)); },
    });
  }

  /** 27000 -> '7h 30m' */
  hours(seconds: number): string {
    const minutes = Math.floor(seconds / 60);
    return `${Math.floor(minutes / 60)}h ${String(minutes % 60).padStart(2, '0')}m`;
  }

  private static isoDate(offsetDays: number): string {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
}
