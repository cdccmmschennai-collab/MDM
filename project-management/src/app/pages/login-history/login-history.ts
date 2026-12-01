import { Component, OnInit } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { AdminService, AppUser, LoginHistoryRow } from '../../services/admin.service';
import { ErrorHandlerService } from '../../services/error-handler.service';

/** Admin screen (read-only): who logged in / out, when, from where, and failed attempts. */
@Component({
  selector: 'app-login-history',
  imports: [SharedModule],
  templateUrl: './login-history.html',
  styleUrl: './login-history.scss',
})
export class LoginHistory implements OnInit {
  rows: LoginHistoryRow[] = [];
  users: AppUser[] = [];
  loading = false;

  userFilter: number | null = null;
  statusFilter: string | null = null;
  dateFrom = LoginHistory.isoDate(-30);
  dateTo = LoginHistory.isoDate(0);

  readonly statusOptions = [
    { label: 'Success', value: 'success' },
    { label: 'Failed', value: 'failed' },
  ];

  // Flat columns used by the CSV export
  readonly exportColumns = [
    { field: 'username', header: 'Username' },
    { field: 'role_name', header: 'Role' },
    { field: 'status', header: 'Status' },
    { field: 'login_at_text', header: 'Login time' },
    { field: 'logout_at_text', header: 'Logout time' },
    { field: 'duration_text', header: 'Duration' },
    { field: 'session_text', header: 'Session' },
    { field: 'ip_address', header: 'IP address' },
    { field: 'user_agent', header: 'Browser' },
  ];

  constructor(private admin: AdminService, private errors: ErrorHandlerService) {}

  ngOnInit(): void {
    this.admin.getUsers().subscribe({
      next: users => this.users = users,
      error: err => this.errors.handleError(err, null, 'Load users failed'),
    });
    this.load();
  }

  load(): void {
    this.loading = true;
    this.admin.getLoginHistory({
      user: this.userFilter, status: this.statusFilter, from: this.dateFrom, to: this.dateTo,
    }).subscribe({
      next: rows => {
        this.rows = rows.map(r => ({
          ...r,
          login_at_text: LoginHistory.formatDate(r.login_at),
          logout_at_text: LoginHistory.formatDate(r.logout_at),
          duration_text: this.duration(r.duration_seconds),
          session_text: this.sessionLabel(r),
        }));
        this.loading = false;
      },
      error: err => {
        this.loading = false;
        this.errors.handleError(err, null, 'Load login history failed');
      },
    });
  }

  reset(): void {
    this.userFilter = null;
    this.statusFilter = null;
    this.dateFrom = LoginHistory.isoDate(-30);
    this.dateTo = LoginHistory.isoDate(0);
    this.load();
  }

  duration(seconds: number | null): string {
    if (seconds === null || seconds === undefined) return '';
    const h = Math.floor(seconds / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    if (h) return `${h}h ${m}m`;
    return m ? `${m}m` : `${seconds}s`;
  }

  sessionLabel(row: LoginHistoryRow): string {
    switch (row.session_state) {
      case 'active': return 'Active';
      case 'logged_out': return 'Logged out';
      case 'expired': return 'Expired';
      default: return '';
    }
  }

  sessionSeverity(row: LoginHistoryRow): 'success' | 'info' | 'secondary' {
    return row.session_state === 'active' ? 'success' : row.session_state === 'logged_out' ? 'info' : 'secondary';
  }

  /** Short browser name from the user-agent string. */
  browser(ua: string): string {
    if (!ua) return '';
    const known: [RegExp, string][] = [
      [/Edg\//, 'Edge'], [/OPR\//, 'Opera'], [/Chrome\//, 'Chrome'],
      [/Firefox\//, 'Firefox'], [/Safari\//, 'Safari'],
    ];
    const name = known.find(([re]) => re.test(ua))?.[1] ?? 'Other';
    const os = /Windows/.test(ua) ? 'Windows' : /Android/.test(ua) ? 'Android'
      : /iPhone|iPad/.test(ua) ? 'iOS' : /Mac OS/.test(ua) ? 'macOS' : /Linux/.test(ua) ? 'Linux' : '';
    return os ? `${name} · ${os}` : name;
  }

  private static isoDate(offsetDays: number): string {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  }

  private static formatDate(value: string | null): string {
    if (!value) return '';
    const d = new Date(value);
    const pad = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  }
}
