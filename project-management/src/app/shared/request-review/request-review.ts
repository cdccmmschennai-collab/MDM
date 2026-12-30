import { Component, EventEmitter, Input, OnChanges, Output, SimpleChanges } from '@angular/core';
import { TextareaModule } from 'primeng/textarea';
import { SharedModule } from '../shared-module';
import { NotificationService } from '../../services/notification-service';
import {
  ChangeRequestDetail, ChangeRequestRow, WorkflowService, formatDateTime, statusSeverity,
} from '../../services/workflow.service';

/**
 * One material change request: what it changes (current record vs proposed), its history, and - for the
 * request's Team Leader (or an Admin) while it is Submitted - Approve / Reject with remarks.
 * Used by the TL Approvals dashboard and My Material Requests.
 */
@Component({
  selector: 'app-request-review',
  imports: [SharedModule, TextareaModule],
  templateUrl: './request-review.html',
  styleUrl: './request-review.scss',
  host: { class: 'wf-scope' },   // Workflow orange buttons (styles.scss)
})
export class RequestReview implements OnChanges {
  @Input() requestId: number | null = null;
  /** Opened from a row's Approve / Reject button: that action is preselected. */
  @Input() action: 'approve' | 'reject' | null = null;
  /** Approved or rejected: the caller refreshes its list. */
  @Output() decided = new EventEmitter<ChangeRequestRow>();

  detail: ChangeRequestDetail | null = null;
  loading = false;
  loadError: string | null = null;
  remarks = '';
  busy = false;
  showUnchanged = false;
  /** the record changed since the request started; the TL confirmed overwriting it */
  confirmStale = false;
  pendingAction: 'approve' | 'reject' | null = null;

  readonly severity = statusSeverity;
  readonly fmt = formatDateTime;

  constructor(private workflow: WorkflowService, private notify: NotificationService) {}

  ngOnChanges(changes: SimpleChanges): void {
    if (changes['requestId']) this.load();
    if (changes['action']) this.pendingAction = this.action;
  }

  load(): void {
    this.detail = null;
    this.loadError = null;
    this.remarks = '';
    this.confirmStale = false;
    if (!this.requestId) return;
    this.loading = true;
    this.workflow.detail(this.requestId).subscribe({
      next: d => { this.detail = d; this.loading = false; },
      error: err => { this.loadError = WorkflowService.message(err, 'Could not load the request.'); this.loading = false; },
    });
  }

  get headerRows() {
    const rows = this.detail?.diff.header ?? [];
    return this.showUnchanged ? rows : rows.filter(r => r.changed);
  }

  get attributeRows() {
    const rows = this.detail?.diff.attributes ?? [];
    return this.showUnchanged ? rows : rows.filter(r => r.change !== 'same');
  }

  get manufacturerRows() {
    const rows = this.detail?.diff.manufacturers ?? [];
    return this.showUnchanged ? rows : rows.filter(r => r.change !== 'same');
  }

  changeLabel(change: string): string {
    return { added: 'Added', removed: 'Removed', changed: 'Changed', same: 'Unchanged' }[change] ?? change;
  }

  changeSeverity(change: string): 'success' | 'danger' | 'warn' | 'secondary' {
    return change === 'added' ? 'success' : change === 'removed' ? 'danger' : change === 'changed' ? 'warn' : 'secondary';
  }

  approve(force = false): void {
    if (!this.detail || this.busy) return;
    if (this.detail.stale && !force && !this.confirmStale) {
      this.confirmStale = true;     // ask first (the server would refuse with code 'stale' anyway)
      return;
    }
    this.busy = true;
    this.workflow.approve(this.detail.id, this.remarks.trim(), force || this.confirmStale).subscribe({
      next: row => {
        this.busy = false;
        this.notify.success('Approved', row.status === 'PENDING_PM'
          ? `Material ${row.material_code} was sent to the Project Manager for final approval.`
          : `Material ${row.material_code} has been ${row.project_material ? 'approved' : 'updated'}.`);
        this.decided.emit(row);
        this.load();
      },
      error: err => {
        this.busy = false;
        if (WorkflowService.code(err) === 'stale') { this.confirmStale = true; this.load(); return; }
        this.notify.error('Approve failed', WorkflowService.message(err));
        if (WorkflowService.code(err) === 'decided') this.load();
      },
    });
  }

  reject(): void {
    if (!this.detail || this.busy) return;
    if (!this.remarks.trim()) {
      this.notify.warn('Remarks required', 'Enter the reason for rejection so the employee can correct it.');
      return;
    }
    this.busy = true;
    this.workflow.reject(this.detail.id, this.remarks.trim()).subscribe({
      next: row => {
        this.busy = false;
        this.notify.success('Rejected', `The request was returned to ${row.employee_name}.`);
        this.decided.emit(row);
        this.load();
      },
      error: err => {
        this.busy = false;
        this.notify.error('Reject failed', WorkflowService.message(err));
        if (WorkflowService.code(err) === 'decided') this.load();
      },
    });
  }
}
