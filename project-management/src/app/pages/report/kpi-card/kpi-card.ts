import { ChangeDetectionStrategy, Component, Input } from '@angular/core';
import { CommonModule } from '@angular/common';

/** Dashboard summary card: icon, label, large value, optional hint. Values come from the caller (API data). */
@Component({
  selector: 'app-kpi-card',
  imports: [CommonModule],
  changeDetection: ChangeDetectionStrategy.OnPush,
  template: `
    <div class="kpi-card" [ngClass]="'tone-' + tone">
      <div class="kpi-icon"><i [class]="icon"></i></div>
      <div class="kpi-body">
        <div class="kpi-label">{{ label }}</div>
        <div class="kpi-value" *ngIf="!loading || value !== null; else skeleton">
          <ng-container *ngIf="value !== null; else dash">{{ value | number: format }}{{ suffix }}<span class="kpi-percent" *ngIf="percent !== null">({{ percent | number: percentFormat }}%)</span></ng-container>
        </div>
        <div class="kpi-hint" *ngIf="hint">{{ hint }}</div>
      </div>
    </div>
    <ng-template #skeleton><div class="kpi-skeleton"></div></ng-template>
    <ng-template #dash><span class="kpi-dash">-</span></ng-template>
  `,
  styles: [`
    :host { display: block; height: 100%; }
    .kpi-card { height: 100%; display: flex; align-items: center; gap: 14px; padding: 16px 18px;
      background: #fff; border-radius: 12px; border: 1px solid #e6ecf3; border-left: 4px solid var(--tone);
      box-shadow: 0 2px 8px rgba(11, 37, 69, .06); }
    .kpi-icon { flex: 0 0 48px; height: 48px; border-radius: 12px; display: grid; place-items: center;
      background: var(--tone-bg); color: var(--tone); font-size: 1.35rem; }
    .kpi-body { min-width: 0; }
    .kpi-label { font-size: .8rem; font-weight: 600; color: #5b6b7f; text-transform: uppercase; letter-spacing: .03em; }
    .kpi-value { font-size: 1.75rem; font-weight: 700; color: #0b2545; line-height: 1.2; white-space: nowrap; }
    .kpi-percent { margin-left: 6px; font-size: .8em; font-weight: 500; color: #7a8899; }
    .kpi-hint { font-size: .78rem; color: #7a8899; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .kpi-dash { color: #a0aab6; }
    .kpi-skeleton { width: 90px; height: 28px; margin: 4px 0; border-radius: 6px;
      background: linear-gradient(90deg, #eef2f7 25%, #e2e8f0 50%, #eef2f7 75%); background-size: 200% 100%;
      animation: kpi-shimmer 1.2s infinite; }
    @keyframes kpi-shimmer { to { background-position: -200% 0; } }
    .tone-blue { --tone: #1e6fd9; --tone-bg: #e8f1fd; }
    .tone-green { --tone: #1f9d55; --tone-bg: #e7f6ee; }
    .tone-orange { --tone: #e8710a; --tone-bg: #fdf0e3; }
    .tone-purple { --tone: #7048e8; --tone-bg: #efeafd; }
  `],
})
export class KpiCard {
  @Input() label = '';
  @Input() value: number | null = null;
  /** Optional percentage shown in brackets beside the value. */
  @Input() percent: number | null = null;
  @Input() percentFormat = '1.0-1';
  @Input() icon = 'pi pi-box';
  @Input() tone: 'blue' | 'green' | 'orange' | 'purple' = 'blue';
  @Input() suffix = '';
  @Input() format = '1.0-0';
  @Input() hint = '';
  @Input() loading = false;
}
