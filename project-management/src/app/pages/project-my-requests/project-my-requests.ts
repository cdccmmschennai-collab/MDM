import { Component } from '@angular/core';
import { Router } from '@angular/router';
import { ConfirmationService } from 'primeng/api';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { RequestReview } from '../../shared/request-review/request-review';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { NotificationService } from '../../services/notification-service';
import { MaterialRow, ProjectMaterialService } from '../../services/project-material.service';
import { formatDateTime, statusSeverity } from '../../services/workflow.service';

/**
 * Project 1101 > My Material Requests (Workflow): as in Project 1100, the user's own drafts and submitted materials with
 * their stage and the remarks. Withdraw is for drafts only (My Drafts: Delete): a Material Code stays for good.
 */
@Component({
  selector: 'app-project-my-requests',
  imports: [SharedModule, RequestReview],
  templateUrl: './project-my-requests.html',
  styleUrl: '../my-requests/my-requests.scss',
})
export class ProjectMyRequests {
  rows: MaterialRow[] = [];
  total = 0;
  loading = false;
  first = 0;
  pageSize = 25;
  /** the material being submitted: its buttons are off until the answer */
  busy: number | null = null;

  status = 'OPEN';
  readonly statusOptions = [
    { label: 'Open (draft, submitted, rejected)', value: 'OPEN' },
    { label: 'Draft', value: 'DRAFT' },
    { label: 'Submitted', value: 'SUBMITTED' },
    { label: 'Waiting for PM', value: 'PENDING_PM' },
    { label: 'Rejected', value: 'REJECTED' },
    { label: 'Approved', value: 'APPROVED' },
    { label: 'All', value: '' },
  ];

  reviewOpen = false;
  reviewId: number | null = null;

  readonly severity = statusSeverity;
  readonly fmt = formatDateTime;

  constructor(private service: ProjectMaterialService, private errors: ErrorHandlerService,
              private notify: NotificationService, private confirm: ConfirmationService, private router: Router) {}

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.load();
  }

  load(): void {
    this.loading = true;
    this.service.list('mine', Math.floor(this.first / this.pageSize) + 1, this.pageSize, '', this.status).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = false; },
      error: err => { this.loading = false; this.errors.handle(err, 'Load Failed'); },
    });
  }

  reload(): void {
    this.first = 0;
    this.load();
  }

  canChange(row: MaterialRow): boolean {
    return row.status_code === 'DRAFT' || row.status_code === 'REJECTED';
  }

  view(row: MaterialRow): void {
    this.reviewId = row.request;
    this.reviewOpen = true;
  }

  edit(row: MaterialRow): void {
    this.router.navigate(['/item-master-2', 'm' + row.id], { state: { show: row.id } });
  }

  /** The saved material as it is; what is still missing is refused by the server, as on its page. */
  submit(row: MaterialRow): void {
    const name = row.material_code || row.short_desc;
    this.busy = row.id;
    this.service.get(row.id).subscribe({
      next: material => {
        this.busy = null;
        this.confirm.confirm({
          header: 'Submit for approval',
          message: (material.references.length ? '' : 'Manufacturer details are not filled. ')
            + `Send ${name} to the Team Leader of its discipline?`,
          icon: 'pi pi-send',
          accept: () => {
            this.busy = row.id;
            // rows of attributes deleted from the master stay as saved, they cannot be sent back
            this.service.save({ ...material, attributes: material.attributes.filter(a => a.attribute !== null) }, true).subscribe({
              next: m => { this.busy = null; this.notify.success('Submitted', `Material ${m.material_code} was sent for approval.`); this.load(); },
              error: err => { this.busy = null; this.errors.handle(err, 'Submit Failed'); },
            });
          },
        });
      },
      error: err => { this.busy = null; this.errors.handle(err, 'Load Failed'); },
    });
  }

  withdraw(row: MaterialRow): void {
    this.confirm.confirm({
      header: 'Withdraw draft',
      message: `Discard the draft "${row.short_desc}"? It can no longer be opened or submitted.`,
      icon: 'pi pi-exclamation-triangle',
      accept: () => this.service.remove(row.id).subscribe({
        next: () => { this.notify.success('Withdrawn', `The draft "${row.short_desc}" was discarded.`); this.load(); },
        error: err => this.errors.handle(err, 'Withdraw Failed'),
      }),
    });
  }
}
