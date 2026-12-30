import { Component, HostListener, OnDestroy, OnInit } from '@angular/core';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { WeeklyDay, WeeklyProduction, WorkflowService, progressTone } from '../../services/workflow.service';

/** Weekly Production Summary (My Work): the user's own production on each day of this week against that day's target, in
 *  the project that is open. The same figures and colours as Daily Production. */
@Component({
  selector: 'app-weekly-production',
  imports: [SharedModule],
  templateUrl: './weekly-production.html',
  styleUrl: './weekly-production.scss',
})
export class WeeklyProductionCard implements OnInit, OnDestroy {
  data: WeeklyProduction | null = null;
  loading = true;
  /** what is counted in each project */
  readonly workName: Record<string, string> = { '1100': 'Daily Production', '1101': 'Material Code Generation' };
  private request?: Subscription;

  constructor(private workflow: WorkflowService) {}

  ngOnInit(): void {
    this.load();
  }

  ngOnDestroy(): void {
    this.request?.unsubscribe();
  }

  /** Materials are also submitted in other browser tabs: read again when the user comes back to this one. */
  @HostListener('document:visibilitychange')
  onVisible(): void {
    if (document.visibilityState === 'visible') this.load();
  }

  load(): void {
    this.request?.unsubscribe();
    this.request = this.workflow.weeklyProduction().subscribe({
      next: d => { this.data = d; this.loading = false; },
      error: () => this.loading = false,          // a failed refresh keeps the figures on screen
    });
  }

  /** A day that has not come yet has no colour. */
  tone(day: WeeklyDay): string {
    const base = this.data && day.date <= this.data.today ? day.target : 0;
    return progressTone({ count: day.completed, base, done: day.completed });
  }

  /** The bar stops at 100%; the number shows the real percentage. */
  bar(day: WeeklyDay): number {
    return Math.min(day.percent, 100);
  }
}
