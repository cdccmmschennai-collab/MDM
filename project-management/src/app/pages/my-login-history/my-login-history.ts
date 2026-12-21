import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { AccountService } from '../../services/account.service';
import { LoginHistoryRow } from '../../services/admin.service';
import { NotificationService } from '../../services/notification-service';

/** Login History (profile menu): the user's own logins and logouts, latest first. The admin screen is login-history. */
@Component({
  selector: 'app-my-login-history',
  imports: [SharedModule, RouterLink],
  templateUrl: './my-login-history.html',
  styleUrl: '../../shared/_my-work-page.scss',
})
export class MyLoginHistory {
  rows: LoginHistoryRow[] = [];
  total = 0;
  loading = true;
  failed = false;
  first = 0;
  pageSize = 25;

  constructor(private accounts: AccountService, private notify: NotificationService) {}

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.loading = true;
    this.accounts.loginHistory(Math.floor(this.first / this.pageSize) + 1, this.pageSize).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = this.failed = false; },
      error: () => {
        this.loading = false;
        this.failed = true;
        this.notify.error('Load failed', 'Your login history could not be loaded.');
      },
    });
  }

  otherDay(row: LoginHistoryRow): boolean {
    return !!row.logout_at && row.logout_at.slice(0, 10) !== row.login_at.slice(0, 10);
  }

  /** Session length; empty when the browser was closed without logging out (the real end is not known). */
  duration(row: LoginHistoryRow): string {
    if (row.duration_seconds === null || (!row.logout_at && row.session_state === 'expired')) return '–';
    const h = Math.floor(row.duration_seconds / 3600);
    const m = Math.floor((row.duration_seconds % 3600) / 60);
    return h ? `${h}h ${m}m` : m ? `${m}m` : `${row.duration_seconds}s`;
  }
}
