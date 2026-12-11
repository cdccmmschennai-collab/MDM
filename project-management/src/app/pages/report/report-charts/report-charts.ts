import { ChangeDetectionStrategy, Component, Input, OnChanges } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ChartModule } from 'primeng/chart';

const GREEN = '#1f9d55';
const ORANGE = '#e8710a';
const GREY = '#c3ccd8';

/**
 * Report Summary (discipline-wise bar chart) + Report Status (doughnut) for the active report.
 * Built only from the report API's own summary rows / total row; nothing is invented.
 */
@Component({
  selector: 'app-report-charts',
  imports: [CommonModule, ChartModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  templateUrl: './report-charts.html',
  styleUrl: './report-charts.scss',
})
export class ReportCharts implements OnChanges {
  /** Discipline rows of the active report (already filtered by the page's Discipline filter). */
  @Input() rows: any[] = [];
  /** Row the doughnut describes: the report's Total row, or the selected discipline's row. */
  @Input() total: any = null;
  @Input() completeKey = 'complete_items';
  @Input() completeLabel = 'Complete';
  @Input() incompleteLabel = 'Incomplete';
  @Input() title = '';
  @Input() totalLabel = 'Total Items';
  @Input() loading = false;

  barData: any = null;
  doughnutData: any = null;
  totalItems = 0;
  completePct = 0;
  legend: { label: string; value: number; pct: number; color: string }[] = [];

  readonly barOptions = {
    maintainAspectRatio: false,
    plugins: {
      legend: { position: 'top', align: 'end', labels: { usePointStyle: true, boxWidth: 8, color: '#3d4b5c' } },
      tooltip: { mode: 'index', intersect: false },
    },
    scales: {
      x: { grid: { display: false }, ticks: { color: '#3d4b5c', font: { weight: 600 } } },
      y: { beginAtZero: true, grid: { color: '#eef2f7' }, ticks: { color: '#7a8899', precision: 0 } },
    },
  };

  readonly doughnutOptions = {
    maintainAspectRatio: false,
    cutout: '72%',
    plugins: { legend: { display: false } },
  };

  ngOnChanges() {
    const rows = this.rows || [];
    this.barData = rows.length ? {
      labels: rows.map(r => r.discipline || '-'),
      datasets: [
        { label: this.completeLabel, data: rows.map(r => r[this.completeKey] || 0),
          backgroundColor: GREEN, borderRadius: 4, maxBarThickness: 38 },
        { label: this.incompleteLabel, data: rows.map(r => r.items || 0),
          backgroundColor: ORANGE, borderRadius: 4, maxBarThickness: 38 },
      ],
    } : null;

    const t = this.total;
    this.totalItems = t?.total_items || 0;
    const complete = t?.[this.completeKey] || 0;
    const incomplete = t?.items || 0;
    // Records the report counts in total but in neither bucket (only possible in some reports)
    const other = Math.max(this.totalItems - complete - incomplete, 0);
    const pct = (v: number) => this.totalItems ? Math.round(v * 1000 / this.totalItems) / 10 : 0;
    this.completePct = pct(complete);

    this.legend = [
      { label: this.completeLabel, value: complete, pct: pct(complete), color: GREEN },
      { label: this.incompleteLabel, value: incomplete, pct: pct(incomplete), color: ORANGE },
    ];
    if (other) this.legend.push({ label: 'Other', value: other, pct: pct(other), color: GREY });

    this.doughnutData = this.totalItems ? {
      labels: this.legend.map(l => l.label),
      datasets: [{ data: this.legend.map(l => l.value), backgroundColor: this.legend.map(l => l.color),
        borderWidth: 2, borderColor: '#fff' }],
    } : null;
  }
}
