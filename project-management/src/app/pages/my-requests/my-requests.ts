import { Component, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { ConfirmationService } from 'primeng/api';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { RequestReview } from '../../shared/request-review/request-review';
import { NotificationService } from '../../services/notification-service';
import {
  ChangeRequestRow, WorkflowMe, WorkflowService, editorLink, formatDateTime, statusSeverity,
} from '../../services/workflow.service';

/**
 * My Material Requests: the logged-in employee's own drafts and requests (drafts are visible to them only).
 * Edit opens the material in Material Enrichment Update with the draft loaded; Submit sends it to the TL;
 * a rejected request shows the TL's remarks and can be corrected and resubmitted.
 */
@Component({
  selector: 'app-my-requests',
  imports: [SharedModule, RequestReview],
  templateUrl: './my-requests.html',
  styleUrl: './my-requests.scss',
})
export class MyRequests implements OnInit {
  me: WorkflowMe | null = null;
  rows: ChangeRequestRow[] = [];
  total = 0;
  loading = false;
  first = 0;
  pageSize = 25;

  status = 'OPEN';
  readonly statusOptions = [
    { label: 'Open (draft, submitted, rejected)', value: 'OPEN' },
    { label: 'Draft', value: 'DRAFT' },
    { label: 'Submitted', value: 'SUBMITTED' },
    { label: 'Waiting for PM', value: 'PENDING_PM' },
    { label: 'Rejected', value: 'REJECTED' },
    { label: 'Approved', value: 'APPROVED' },
    { label: 'Withdrawn', value: 'WITHDRAWN' },
    { label: 'All', value: '' },
  ];

  reviewOpen = false;
  reviewId: number | null = null;

  readonly severity = statusSeverity;
  readonly fmt = formatDateTime;

  constructor(private workflow: WorkflowService, private notify: NotificationService,
              private confirm: ConfirmationService, private router: Router) {}

  ngOnInit(): void {
    this.workflow.me().subscribe(me => this.me = me);
  }

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.load();
  }

  load(): void {
    this.loading = true;
    this.workflow.myRequests({
      status: this.status, page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize,
    }).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = false; },
      error: err => { this.loading = false; this.notify.error('Load failed', WorkflowService.message(err)); },
    });
  }

  reload(): void {
    this.first = 0;
    this.load();
  }

  canChange(row: ChangeRequestRow): boolean {
    return row.status === 'DRAFT' || row.status === 'REJECTED';
  }

  view(row: ChangeRequestRow): void {
    this.reviewId = row.id;
    this.reviewOpen = true;
  }

  edit(row: ChangeRequestRow): void {
    const link = editorLink(row);
    if (link) this.router.navigate(link.commands, { queryParams: link.queryParams });
  }

  submit(row: ChangeRequestRow): void {
    const tl = this.me?.team?.leader?.name;
    this.confirm.confirm({
      header: 'Submit for approval',
      message: `Send the change to material ${row.material_code} to ${tl ? tl + ' (your Team Leader)' : 'your Team Leader'}?`,
      icon: 'pi pi-send',
      accept: () => this.workflow.submit(row.id).subscribe({
        next: () => { this.notify.success('Submitted', `Material ${row.material_code} was sent for approval.`); this.load(); },
        error: err => this.notify.error('Submit failed', WorkflowService.message(err)),
      }),
    });
  }

  withdraw(row: ChangeRequestRow): void {
    this.confirm.confirm({
      header: 'Withdraw request',
      message: `Discard your change to material ${row.material_code}? The material record is not affected.`,
      icon: 'pi pi-exclamation-triangle',
      accept: () => this.workflow.withdraw(row.id).subscribe({
        next: () => { this.notify.success('Withdrawn', `Your change to ${row.material_code} was discarded.`); this.load(); },
        error: err => this.notify.error('Withdraw failed', WorkflowService.message(err)),
      }),
    });
  }
}
