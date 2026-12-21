import { Directive, inject } from '@angular/core';
import { Router } from '@angular/router';
import { TableLazyLoadEvent } from 'primeng/table';
import { NotificationService } from '../services/notification-service';
import {
  MY_STATUS_LABEL, MyRequestRow, WorkflowService, editorLink, statusSeverity,
} from '../services/workflow.service';

/**
 * A paged table of the logged-in user's own requests in one status group (My Drafts, Submitted Items and the
 * Returned Items of Audit Trail). The server returns the user's own requests only.
 */
@Directive()
export abstract class MyRequestList {
  /** status filter of GET my-requests/ */
  protected abstract readonly listStatus: string;

  rows: MyRequestRow[] = [];
  total = 0;
  loading = true;
  failed = false;
  first = 0;
  pageSize = 25;

  readonly statusLabel = MY_STATUS_LABEL;
  readonly severity = statusSeverity;

  protected readonly workflow = inject(WorkflowService);
  protected readonly notify = inject(NotificationService);
  private readonly router = inject(Router);

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.loading = true;
    this.workflow.myRequests({
      status: this.listStatus, page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize,
    }).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = this.failed = false; },
      error: err => {
        this.loading = false;
        this.failed = true;
        this.notify.error('Load failed', WorkflowService.message(err));
      },
    });
  }

  /** Text of the empty table. */
  emptyText(none: string): string {
    return this.loading ? 'Loading…' : this.failed ? 'The list could not be loaded.' : none;
  }

  /** Opens the request in Material Enrichment Update, with the saved change loaded. */
  edit(row: MyRequestRow): void {
    const link = editorLink(row);
    if (link) this.router.navigate(link.commands, { queryParams: link.queryParams });
  }
}
