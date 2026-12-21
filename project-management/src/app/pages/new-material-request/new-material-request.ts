import { Component } from '@angular/core';
import { Router } from '@angular/router';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { NotificationService } from '../../services/notification-service';
import { MaterialRow, WorkflowService, editorLink, statusSeverity } from '../../services/workflow.service';

/**
 * New Material Request: look for the material among the existing ones (duplicate check), then open it in
 * Material Enrichment Update to classify it; Save Draft and Submit there are the usual workflow.
 */
@Component({
  selector: 'app-new-material-request',
  imports: [SharedModule],
  templateUrl: './new-material-request.html',
  styleUrl: './new-material-request.scss',
})
export class NewMaterialRequest {
  search = '';
  partNumber = '';
  /** filter of the results on screen (typing does not change them until Check is pressed) */
  private applied = { search: '', part_number: '' };

  searched = false;
  loading = false;
  rows: MaterialRow[] = [];
  total = 0;
  first = 0;
  pageSize = 25;

  readonly severity = statusSeverity;

  constructor(private workflow: WorkflowService, private notify: NotificationService, private router: Router) {}

  get canCheck(): boolean {
    return !!(this.search.trim() || this.partNumber.trim()) && !this.loading;
  }

  check(): void {
    if (!this.canCheck) return;
    this.applied = { search: this.search.trim(), part_number: this.partNumber.trim() };
    this.first = 0;
    this.load();
  }

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.load();
  }

  clear(): void {
    this.search = this.partNumber = '';
    this.searched = false;
    this.rows = [];
    this.total = 0;
  }

  classify(row: MaterialRow): void {
    const link = editorLink(row);
    if (link) this.router.navigate(link.commands, { queryParams: link.queryParams });
  }

  private load(): void {
    this.loading = true;
    this.workflow.materials({
      ...this.applied, page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize,
    }).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.searched = true; this.loading = false; },
      error: err => { this.loading = false; this.notify.error('Search failed', WorkflowService.message(err)); },
    });
  }
}
