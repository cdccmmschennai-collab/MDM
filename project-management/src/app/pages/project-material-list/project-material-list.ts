import { Component } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ConfirmationService } from 'primeng/api';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { RequestReview } from '../../shared/request-review/request-review';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { NotificationService } from '../../services/notification-service';
import { MY_STATUS_LABEL, statusSeverity } from '../../services/workflow.service';
import { MaterialList, MaterialRow, ProjectMaterialService } from '../../services/project-material.service';

const TEXTS: Partial<Record<MaterialList, { title: string; empty: string }>> = {
  queue: { title: 'All Drafts', empty: 'There are no drafts. Use New Material to enter a material.' },
  drafts: { title: 'My Drafts', empty: 'You have no drafts. Save in Material Enrichment Update adds one here.' },
  all: { title: 'All Materials', empty: 'No materials match.' },
  submitted: { title: 'Submitted Items', empty: 'You have not submitted any materials yet.' },
  returned: { title: 'Returned Items', empty: 'Nothing has been returned to you.' },
};

/**
 * Project 1101 > All Drafts and All Materials (of all users), My Drafts, Submitted Items and Returned Items (the user's
 * own; returned = rejected by the Team Leader or Project Manager), chosen by the route's data.list. Not kept alive: read
 * again on every visit. History: the change and its approvals, as View of Submitted Items in Project 1100.
 */
@Component({
  selector: 'app-project-material-list',
  imports: [SharedModule, RouterLink, RequestReview],
  templateUrl: './project-material-list.html',
  styleUrl: '../../shared/_project-list-page.scss',
  host: { class: 'wf-scope' },   // orange buttons (styles.scss), as on My Drafts of Project 1100
})
export class ProjectMaterialList {
  readonly list: MaterialList;
  /** lists with a Material Code column */
  readonly coded: boolean;
  readonly severity = statusSeverity;
  readonly statusLabel = MY_STATUS_LABEL;
  readonly statusOptions = ['DRAFT', 'SUBMITTED', 'PENDING_PM', 'REJECTED', 'APPROVED'].map(value => ({ value, label: MY_STATUS_LABEL[value] }));
  /** All Materials: the chosen status, null = all */
  status: string | null = null;
  reviewId: number | null = null;
  readonly texts: { title: string; empty: string };
  rows: MaterialRow[] = [];
  total = 0;
  first = 0;
  pageSize = 12;
  search = '';
  loading = true;
  failed = false;
  private request?: Subscription;

  constructor(route: ActivatedRoute, private service: ProjectMaterialService, private router: Router,
              private errors: ErrorHandlerService, private notify: NotificationService, private confirm: ConfirmationService) {
    this.list = route.snapshot.data['list'];
    this.texts = TEXTS[this.list]!;
    this.coded = ['all', 'submitted', 'returned'].includes(this.list);
  }

  load(event?: { first?: number | null; rows?: number | null }): void {
    this.first = event?.first ?? 0;
    this.pageSize = event?.rows ?? this.pageSize;
    this.loading = true;
    this.request?.unsubscribe();        // only the latest search / page counts
    this.request = this.service.list(this.list, this.first / this.pageSize + 1, this.pageSize, this.search.trim(), this.status ?? '').subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = this.failed = false; },
      error: err => { this.loading = false; this.failed = true; this.errors.handle(err, 'Load Failed'); },
    });
  }

  get emptyText(): string {
    return this.loading ? 'Loading…' : this.failed ? 'The list could not be loaded.'
      : this.search || this.status ? 'No material matches the search.' : this.texts.empty;
  }

  get action(): { label: string; icon: string } {
    switch (this.list) {
      case 'all':
      case 'submitted': return { label: 'Open', icon: 'pi-eye' };
      case 'returned': return { label: 'Correct', icon: 'pi-pencil' };
      case 'drafts': return { label: 'Continue', icon: 'pi-pencil' };
      default: return { label: 'Enrich', icon: 'pi-pencil' };
    }
  }

  /** Each material opens in its own header tab (route item-master-2/m<id>). `show`: what the page must show when
   *  it is already open, because Previous / Next may have moved it to another material (ProjectMaterialEntry). */
  open(row: MaterialRow): void {
    this.router.navigate(['/item-master-2', 'm' + row.id], { state: { show: row.id } });
  }

  add(): void {
    this.router.navigate(['/item-master-2'], { state: { show: 'new' } });
  }

  remove(row: MaterialRow): void {
    this.confirm.confirm({
      key: 'draftDelete',
      header: 'Delete draft',
      message: `Delete the draft "${row.short_desc}"? It can no longer be opened or submitted.`,
      icon: 'pi pi-exclamation-triangle',
      rejectButtonProps: { label: 'Cancel', severity: 'secondary', outlined: true },
      acceptButtonProps: { label: 'Delete', severity: 'danger' },
      accept: () => this.service.remove(row.id).subscribe({
        next: () => {
          this.notify.success('Draft deleted', row.short_desc);
          // the last row of a page: show the page before it
          this.load({ first: this.rows.length === 1 ? Math.max(this.first - this.pageSize, 0) : this.first });
        },
        error: err => { this.errors.handle(err, 'Delete Failed'); this.load({ first: this.first }); },
      }),
    });
  }
}
