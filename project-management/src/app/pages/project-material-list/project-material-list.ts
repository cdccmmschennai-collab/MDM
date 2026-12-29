import { Component } from '@angular/core';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ConfirmationService } from 'primeng/api';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { NotificationService } from '../../services/notification-service';
import { MaterialList, MaterialRow, ProjectMaterialService } from '../../services/project-material.service';

const TEXTS: Record<MaterialList, { title: string; empty: string }> = {
  queue: { title: 'All Drafts', empty: 'There are no drafts. Use New Material to enter a material.' },
  drafts: { title: 'My Draft', empty: 'You have no drafts. Save in Material Enrichment Update adds one here.' },
  submitted: { title: 'Submitted', empty: 'You have not submitted any materials yet.' },
};

/**
 * Project 1101 > All Drafts (not submitted, of all users), My Draft and Submitted (the user's own), chosen by
 * the route's data.list. Not kept alive: read again on every visit.
 */
@Component({
  selector: 'app-project-material-list',
  imports: [SharedModule, RouterLink],
  templateUrl: './project-material-list.html',
  styleUrl: '../../shared/_project-list-page.scss',
  host: { class: 'wf-scope' },   // orange buttons (styles.scss), as on My Drafts of Project 1100
})
export class ProjectMaterialList {
  readonly list: MaterialList;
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
    this.texts = TEXTS[this.list];
  }

  load(event?: { first?: number | null; rows?: number | null }): void {
    this.first = event?.first ?? 0;
    this.pageSize = event?.rows ?? this.pageSize;
    this.loading = true;
    this.request?.unsubscribe();        // only the latest search / page counts
    this.request = this.service.list(this.list, this.first / this.pageSize + 1, this.pageSize, this.search.trim()).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = this.failed = false; },
      error: err => { this.loading = false; this.failed = true; this.errors.handle(err, 'Load Failed'); },
    });
  }

  get emptyText(): string {
    return this.loading ? 'Loading…' : this.failed ? 'The list could not be loaded.'
      : this.search ? 'No material matches the search.' : this.texts.empty;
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
