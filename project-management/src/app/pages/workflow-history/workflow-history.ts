import { Component, OnInit } from '@angular/core';
import { TableLazyLoadEvent } from 'primeng/table';
import { SharedModule } from '../../shared/shared-module';
import { NotificationService } from '../../services/notification-service';
import { WorkflowEventRow, WorkflowService, formatDateTime } from '../../services/workflow.service';

/**
 * Workflow History: who saved, submitted, approved or rejected each material, plus team / TL changes.
 * Admin: every team. Team Leader: the teams they lead (the server decides).
 */
@Component({
  selector: 'app-workflow-history',
  imports: [SharedModule],
  templateUrl: './workflow-history.html',
  styleUrl: './workflow-history.scss',
})
export class WorkflowHistory implements OnInit {
  rows: WorkflowEventRow[] = [];
  total = 0;
  loading = false;
  first = 0;
  pageSize = 50;

  teams: { id: number; code: string }[] = [];
  team: number | null = null;
  action: string | null = null;
  itemCode = '';
  dateFrom = WorkflowHistory.isoDate(-30);
  dateTo = WorkflowHistory.isoDate(0);

  readonly actions = [
    'SAVED', 'SUBMITTED', 'RESUBMITTED', 'TL_APPROVED', 'APPROVED', 'REJECTED', 'WITHDRAWN',
    'TEAM_CREATED', 'TEAM_UPDATED', 'LEADER_CHANGED', 'MEMBER_ADDED', 'MEMBER_REMOVED',
    'CLASS_ASSIGNED', 'CLASS_UNASSIGNED',
  ].map(a => ({ value: a, label: a.replace(/_/g, ' ').toLowerCase().replace(/^\w/, c => c.toUpperCase()) }));

  readonly fmt = formatDateTime;

  constructor(private workflow: WorkflowService, private notify: NotificationService) {}

  ngOnInit(): void {
    this.workflow.tlSummary().subscribe({
      next: s => this.teams = s.teams.map(t => ({ id: t.id, code: t.code })),
      error: () => this.teams = [],
    });
  }

  private filter(): Record<string, any> {
    return { team: this.team, action: this.action, item_code: this.itemCode.trim(), from: this.dateFrom, to: this.dateTo };
  }

  onLazyLoad(event: TableLazyLoadEvent): void {
    this.first = event.first ?? 0;
    this.pageSize = event.rows ?? this.pageSize;
    this.load();
  }

  load(): void {
    this.loading = true;
    this.workflow.history({ ...this.filter(), page: Math.floor(this.first / this.pageSize) + 1, page_size: this.pageSize })
      .subscribe({
        next: page => { this.rows = page.results; this.total = page.count; this.loading = false; },
        error: err => { this.loading = false; this.notify.error('Load failed', WorkflowService.message(err)); },
      });
  }

  search(): void {
    this.first = 0;
    this.load();
  }

  reset(): void {
    this.team = this.action = null;
    this.itemCode = '';
    this.dateFrom = WorkflowHistory.isoDate(-30);
    this.dateTo = WorkflowHistory.isoDate(0);
    this.search();
  }

  exportExcel(): void {
    this.workflow.historyExport(this.filter()).subscribe({
      next: blob => {
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = 'workflow_history.xlsx';
        a.click();
        URL.revokeObjectURL(url);
      },
      error: err => this.notify.error('Export failed', WorkflowService.message(err)),
    });
  }

  actionClass(action: string): string {
    if (action === 'APPROVED') return 'wh-ok';
    if (action === 'REJECTED' || action === 'WITHDRAWN' || action === 'MEMBER_REMOVED') return 'wh-bad';
    if (action === 'SUBMITTED' || action === 'RESUBMITTED' || action === 'TL_APPROVED') return 'wh-warn';
    return '';
  }

  private static isoDate(offsetDays: number): string {
    const d = new Date();
    d.setDate(d.getDate() + offsetDays);
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  }
}
