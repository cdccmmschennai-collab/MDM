import { Component, OnDestroy, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { MaterialProduction, ProjectMaterialService } from '../../services/project-material.service';

/** Project 1101 > Daily Production: Material Codes the user generated per day, look of Daily Production of Project 1100. */
@Component({
  selector: 'app-project-daily-production',
  imports: [SharedModule, RouterLink],
  templateUrl: './project-daily-production.html',
  styleUrls: ['../../shared/_project-list-page.scss', '../daily-production/daily-production.scss'],
})
export class ProjectDailyProduction implements OnInit, OnDestroy {
  data: MaterialProduction | null = null;
  /** the date in the picker (YYYY-MM-DD) */
  date = '';
  loading = false;
  error = '';
  figures: { label: string; count: number }[] = [];
  private request?: Subscription;

  constructor(private service: ProjectMaterialService, private errors: ErrorHandlerService) {}

  ngOnInit(): void { this.load(); }

  ngOnDestroy(): void { this.request?.unsubscribe(); }

  /** No date: today. */
  load(date?: string): void {
    this.request?.unsubscribe();        // a slow answer for the previous date must not replace this one
    this.loading = true;
    this.error = '';
    this.request = this.service.dailyProduction(date).subscribe({
      next: d => {
        const sum = (start: string) => d.days.filter(x => x.day.startsWith(start)).reduce((n, x) => n + x.count, 0);
        this.data = d;
        this.date = d.date;
        this.figures = [
          { label: 'Today', count: sum(d.today) }, { label: 'This month', count: sum(d.today.slice(0, 7)) },
          { label: 'All days', count: sum('') },
        ];
        this.loading = false;
      },
      error: err => {
        this.data = null;               // never the codes of another date
        this.error = this.errors.parseError(err);
        this.loading = false;
      },
    });
  }

  onDate(date: string): void {
    // an emptied or half typed date keeps the day on screen
    if (/^2\d{3}-\d\d-\d\d$/.test(date) && (!this.data || date <= this.data.today)) this.load(date);
  }
}
