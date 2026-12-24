import { Component, OnDestroy, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { PopoverModule } from 'primeng/popover';
import { AuthService } from '../../services/auth.service';
import { TlNotification, WorkflowService } from '../../services/workflow.service';

/**
 * Bell in the top bar for Team Leaders: the materials of their team the Project Manager rejected (Material Code and
 * rejection notes). Information only; the material itself goes back to the employee who submitted it.
 * Checked every POLL_MS while the browser tab is visible; opening the bell marks the listed ones read.
 */
@Component({
  selector: 'app-notification-bell',
  imports: [CommonModule, PopoverModule],
  templateUrl: './notification-bell.html',
  styleUrl: './notification-bell.scss',
})
export class NotificationBell implements OnInit, OnDestroy {
  static readonly POLL_MS = 60000;

  rows: TlNotification[] = [];
  unread = 0;
  isTeamLeader = false;
  private timer: any = null;

  constructor(private workflow: WorkflowService, private auth: AuthService) {}

  get visible(): boolean {
    return this.isTeamLeader || this.rows.length > 0;
  }

  ngOnInit(): void {
    this.load();
    this.timer = setInterval(() => {
      if (this.visible && document.visibilityState === 'visible') this.load();
    }, NotificationBell.POLL_MS);
  }

  ngOnDestroy(): void {
    clearInterval(this.timer);
  }

  load(markRead = false): void {
    if (this.sessionExpired()) return;
    this.workflow.notifications().subscribe({
      next: n => {
        this.isTeamLeader = n.is_team_leader;
        this.unread = n.unread;
        this.rows = n.results;
        if (markRead) this.markRead();
      },
      error: () => {},      // a background check: the next one tries again
    });
  }

  /** The new ones stay highlighted until the list is loaded again. */
  private markRead(): void {
    const ids = this.rows.filter(r => !r.is_read).map(r => r.id);
    if (!ids.length) return;
    this.workflow.markNotificationsRead(ids).subscribe({ next: r => this.unread = r.unread, error: () => {} });
  }

  /** A call with an expired token logs the user out; a background check must not be the one that does it. */
  private sessionExpired(): boolean {
    try {
      const part = (this.auth.getAccessToken() ?? '').split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
      return JSON.parse(atob(part)).exp * 1000 <= Date.now();
    } catch {
      return true;          // no readable token
    }
  }
}
