import { Component, OnDestroy, OnInit } from '@angular/core';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import {
  AnalysisCategory, AnalysisFigures, MY_STATUS_LABEL, WorkAnalysis, WorkflowService, progressTone, statusSeverity,
} from '../../services/workflow.service';

interface ContainerText {
  title: string;
  count: string;        // what the container's count is
  done: string;         // "3 of 5 <done>" under the gauge
  date: string;         // column heading: what the date means
  detail?: string;      // column heading of the container's own details
  rule: string;
  empty: string;
}

/** One page, four independent containers: each has its own route, API category, counts and records. */
const TEXT: Record<AnalysisCategory, ContainerText> = {
  'missing-attributes': {
    title: 'Missing Attributes – All Attributes', count: 'With missing attributes', done: 'have all attributes',
    date: 'Last Worked On', detail: 'Missing Attribute Details',
    rule: 'Material codes you worked on where any attribute, mandatory or optional, is empty or a placeholder such as "---".',
    empty: 'No material codes with missing attributes.',
  },
  'unchanged-submissions': {
    title: 'Unchanged Material Submissions', count: 'Submitted unchanged', done: 'submitted unchanged',
    date: 'Submitted On',
    rule: 'Material codes you submitted exactly as received from the client. If any data was changed, the code is not counted.',
    empty: 'No material codes submitted unchanged.',
  },
  'basic-text': {
    title: 'Basic Text Enrichment', count: 'Basic Text submitted', done: 'submitted',
    date: 'Submitted On', detail: 'Basic Text',
    rule: 'Material codes you submitted with a Basic Text, whether you changed the client text or not. Each code counts once.',
    empty: 'No material codes submitted with a Basic Text.',
  },
  'mandatory-pending': {
    title: 'Mandatory Attributes Pending', count: 'Mandatory pending', done: 'have all mandatory attributes',
    date: 'Last Worked On', detail: 'Pending Mandatory Attributes',
    rule: 'Material codes you worked on that are partly filled in, but still miss a mandatory attribute.',
    empty: 'No material codes with mandatory attributes pending.',
  },
};

@Component({
  selector: 'app-work-analysis',
  imports: [SharedModule, RouterLink],
  templateUrl: './work-analysis.html',
  styleUrls: ['../../shared/_my-work-page.scss', '../daily-production/daily-production.scss', './work-analysis.scss'],
})
export class WorkAnalysisPage implements OnInit, OnDestroy {
  category!: AnalysisCategory;
  text!: ContainerText;
  data: WorkAnalysis | null = null;
  /** the chosen date (YYYY-MM-DD); empty = all dates */
  date = '';
  /** the chosen status; empty = all */
  status = '';
  first = 0;
  pageSize = 25;
  loading = false;
  error: string | null = null;
  /** latest date that can be chosen */
  readonly today = WorkAnalysisPage.localDate(new Date());

  readonly statusLabel = MY_STATUS_LABEL;
  readonly severity = statusSeverity;
  readonly tone = progressTone;
  private request?: Subscription;

  constructor(private workflow: WorkflowService, private route: ActivatedRoute) {}

  private static localDate(d: Date): string {
    const two = (n: number) => String(n).padStart(2, '0');
    return `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;
  }

  ngOnInit(): void {
    this.category = this.route.snapshot.data['category'];
    this.text = TEXT[this.category];
    this.load();
  }

  ngOnDestroy(): void {
    this.request?.unsubscribe();
  }

  load(): void {
    this.request?.unsubscribe();        // a slow answer for the previous choice must not replace this one
    this.loading = true;
    this.error = null;
    this.request = this.workflow.workAnalysis(this.category, {
      date: this.date, status: this.status, page: this.first / this.pageSize + 1, page_size: this.pageSize,
    }).subscribe({
      next: d => { this.data = d; this.loading = false; },
      error: err => {
        this.data = null;               // never the figures of another choice
        this.error = WorkflowService.message(err, 'Could not load the records.');
        this.loading = false;
      },
    });
  }

  /** '' = all dates. A half typed or future date keeps what is on screen. */
  onDate(date: string): void {
    if (date && (!/^2\d{3}-\d\d-\d\d$/.test(date) || date > this.today)) return;
    this.date = date;
    this.show('');
  }

  /** The records behind a count: one status, or '' for all of them. */
  show(status: string): void {
    this.status = status;
    this.first = 0;
    this.load();
  }

  onPage(event: { first?: number | null; rows?: number | null }): void {
    this.first = event.first ?? 0;
    this.load();
  }

  percent(f: AnalysisFigures): number {
    return f.base ? Math.floor(f.done * 100 / f.base) : 0;      // 100% only when nothing is left
  }
}
