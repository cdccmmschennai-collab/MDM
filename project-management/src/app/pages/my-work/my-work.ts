import { Component, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { KeepAliveRouteStrategy } from '../../services/keep-alive-route-strategy';
import { AnalysisCategory, AnalysisFigures, MyWorkSummary, WorkflowService, progressTone } from '../../services/workflow.service';
import { MenuSections } from '../../shared/menu-sections/menu-sections';
import { WeeklyProductionCard } from './weekly-production';

interface WorkCard {
  title: string;
  subtitle: string;
  icon: string;
  route: string;
  fresh?: boolean;                                // open it anew instead of as the user left it
  count?: (s: MyWorkSummary) => number;           // no count: the card shows none
  hint?: (s: MyWorkSummary) => string;
  pending?: boolean;                              // count: the materials still to be worked on
  analysis?: AnalysisCategory;                    // count and progress of this analysis container
  progress?: string;                              // "80% <progress>"; default: complete
}

/**
 * My Work: landing page of the "user" role after login (pageGuard), with that role's daily activities as cards.
 * The route is not kept alive, so the counts are read again on every visit.
 */
@Component({
  selector: 'app-my-work',
  imports: [SharedModule, WeeklyProductionCard, MenuSections],
  templateUrl: './my-work.html',
  styleUrls: ['./my-work.scss', './my-work-tiles.scss'],
})
export class MyWork implements OnInit {
  summary: MyWorkSummary | null = null;
  loading = true;
  pending: number | null = null;
  pendingLoading = true;
  analysis: Record<AnalysisCategory, AnalysisFigures> | null = null;
  analysisLoading = true;
  readonly tone = progressTone;

  readonly cards: WorkCard[] = [
    {
      title: 'Enrichment Queue', icon: 'pi pi-plus-circle', route: 'item-master-2',
      subtitle: 'Classify a material, fill in its attributes and submit it', pending: true,
    },
    {
      title: 'My Drafts', icon: 'pi pi-file-edit', route: 'my-drafts',
      subtitle: 'Continue the requests you saved as draft',
      count: s => s.drafts,
    },
    {
      title: 'Submitted Items', icon: 'pi pi-send', route: 'submitted-items',
      subtitle: 'Your submitted requests and their current status',
      count: s => s.submitted + s.returned + s.completed,
    },
    {
      title: 'All Materials', icon: 'pi pi-box', route: 'all-materials', fresh: true,
      subtitle: 'View all materials and their current status',
      count: s => s.materials,
    },
    {
      title: 'Returned Items', icon: 'pi pi-history', route: 'audit-trail',
      subtitle: 'Items returned to you, with the reason',
      hint: s => s.returned ? `${s.returned} returned for correction` : '',
    },
    {
      title: 'My Status', icon: 'pi pi-chart-bar', route: 'my-status',
      subtitle: 'Overall summary of your work',
    },
    {
      title: 'Daily Production', icon: 'pi pi-gauge', route: 'daily-production',
      subtitle: 'Your work per day against the daily target',
    },
    {
      title: 'Missing Attributes – All Attributes', icon: 'pi pi-list-check', route: 'missing-attributes',
      subtitle: 'Material codes with attributes not filled in', analysis: 'missing-attributes',
    },
    {
      title: 'Unchanged Material Submissions', icon: 'pi pi-equals', route: 'unchanged-submissions',
      subtitle: 'Submitted exactly as received', analysis: 'unchanged-submissions', progress: 'unchanged',
    },
    {
      title: 'Basic Text Enrichment', icon: 'pi pi-align-left', route: 'basic-text-enrichment',
      subtitle: 'Material codes submitted with Basic Text', analysis: 'basic-text',
    },
    {
      title: 'Mandatory Attributes Pending', icon: 'pi pi-exclamation-triangle', route: 'mandatory-pending',
      subtitle: 'Partly filled in, mandatory ones missing', analysis: 'mandatory-pending',
    },
  ];

  constructor(private workflow: WorkflowService, private router: Router, private keepAlive: KeepAliveRouteStrategy) {}

  ngOnInit(): void {
    this.workflow.myWorkSummary().subscribe({
      next: s => { this.summary = s; this.loading = false; },
      error: () => this.loading = false,          // the cards still work; their counts show "–"
    });
    if (this.cards.some(c => c.pending)) {          // not in Project 1101
      this.workflow.enrichmentPending().subscribe({
        next: p => { this.pending = p.pending; this.pendingLoading = false; },
        error: () => this.pendingLoading = false,
      });
    }
    this.workflow.workAnalysisSummary().subscribe({
      next: a => { this.analysis = a; this.analysisLoading = false; },
      error: () => this.analysisLoading = false,
    });
  }

  percent(f: AnalysisFigures): number {
    return f.base ? Math.floor(f.done * 100 / f.base) : 0;
  }

  open(card: WorkCard): void {
    // never the editor: it may hold changes that are not saved yet
    if (card.fresh) this.keepAlive.forget(card.route);
    this.router.navigate(['/', card.route]);
  }
}
