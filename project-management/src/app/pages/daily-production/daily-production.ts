import { Component, OnDestroy, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { DailyProduction, MY_STATUS_LABEL, WorkflowService, statusSeverity } from '../../services/workflow.service';

/** Daily Production (My Work): the user's own work on one day, and the completed count against the daily target. */
@Component({
  selector: 'app-daily-production',
  imports: [SharedModule, RouterLink],
  templateUrl: './daily-production.html',
  styleUrls: ['../../shared/_my-work-page.scss', './daily-production.scss'],
})
export class DailyProductionPage implements OnInit, OnDestroy {
  data: DailyProduction | null = null;
  /** the date in the picker (YYYY-MM-DD) */
  date = '';
  /** the server's today: the latest date that can be chosen */
  today = '';
  loading = false;
  error: string | null = null;

  readonly statusLabel = MY_STATUS_LABEL;
  readonly severity = statusSeverity;
  private request?: Subscription;

  constructor(private workflow: WorkflowService) {}

  ngOnInit(): void {
    this.load();
  }

  ngOnDestroy(): void {
    this.request?.unsubscribe();
  }

  /** No date: today. */
  load(date?: string): void {
    this.request?.unsubscribe();        // a slow answer for the previous date must not replace this one
    this.loading = true;
    this.error = null;
    this.request = this.workflow.dailyProduction(date).subscribe({
      next: d => {
        this.data = d;
        this.date = d.date;
        if (!date) this.today = d.date;
        this.loading = false;
      },
      error: err => {
        this.data = null;               // never the figures of another date
        this.error = WorkflowService.message(err, 'Could not load the daily production.');
        this.loading = false;
      },
    });
  }

  onDate(date: string): void {
    // an emptied or half typed date keeps the day on screen
    if (/^2\d{3}-\d\d-\d\d$/.test(date) && (!this.today || date <= this.today)) this.load(date);
  }

  /** Above 85%: green; 50% to 85%: orange; below 50%: red. */
  get tone(): 'green' | 'orange' | 'red' {
    const percent = this.data?.percent ?? 0;
    return percent > 85 ? 'green' : percent >= 50 ? 'orange' : 'red';
  }

  /** The arc stops at 100%; the number shows the real percentage. */
  get arc(): number {
    return Math.min(this.data?.percent ?? 0, 100);
  }

  get remaining(): number {
    return this.data ? Math.max(this.data.target - this.data.completed, 0) : 0;
  }
}
