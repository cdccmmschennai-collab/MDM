import { Component, OnInit } from '@angular/core';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { NotificationService } from '../../services/notification-service';
import { MaterialRow, MaterialStatus, WorkflowService, statusSeverity } from '../../services/workflow.service';

/** All Materials: every material with its current status (read only). */
@Component({
  selector: 'app-all-materials',
  imports: [SharedModule],
  templateUrl: './all-materials.html',
  styleUrl: './all-materials.scss',
})
export class AllMaterials implements OnInit {
  /** the material codes of the user's team(s), whatever the filters ("19,506 material codes · Mechanical Team");
   *  null = not shown (no team, or the count could not be loaded) */
  teamTotal: number | null = null;
  teamName = '';

  search = '';
  status: MaterialStatus | null = null;

  rows: MaterialRow[] = [];
  total = 0;
  loading = false;
  first = 0;
  pageSize = 25;

  readonly statusOptions: { label: string; value: MaterialStatus }[] = [
    { label: 'Not started', value: 'NOT_STARTED' },
    { label: 'In progress', value: 'IN_PROGRESS' },
    { label: 'Draft (mine)', value: 'DRAFT' },
    { label: 'Waiting for approval', value: 'SUBMITTED' },
    { label: 'Waiting for PM approval', value: 'PENDING_PM' },
    { label: 'Returned', value: 'REJECTED' },
    { label: 'Completed', value: 'COMPLETED' },
  ];

  readonly severity = statusSeverity;

  constructor(private workflow: WorkflowService, private notify: NotificationService) {}

  ngOnInit(): void {
    this.workflow.me().subscribe(me => {
      const teams = me?.team ? [me.team.name] : (me?.led_teams ?? []).map(t => t.name);
      if (!teams.length) return;                 // no team: every material, nothing to show
      this.teamName = teams.join(', ');
      this.workflow.myWorkSummary().subscribe({
        next: s => this.teamTotal = s.materials,
        error: () => this.teamTotal = null,      // no My Work right: the line is simply not shown
      });
    });
  }

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.load();
  }

  load(): void {
    this.loading = true;
    this.workflow.materials({
      search: this.search.trim(), status: this.status,
      page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize,
    }).subscribe({
      next: page => { this.rows = page.results; this.total = page.count; this.loading = false; },
      error: err => { this.loading = false; this.notify.error('Load failed', WorkflowService.message(err)); },
    });
  }

  apply(): void {
    this.first = 0;
    this.load();
  }

  reset(): void {
    this.search = '';
    this.status = null;
    this.apply();
  }
}
