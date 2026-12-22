import { Component, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { KeepAliveRouteStrategy } from '../../services/keep-alive-route-strategy';
import { MyWorkSummary, WorkflowService } from '../../services/workflow.service';

interface WorkCard {
  title: string;
  subtitle: string;
  icon: string;
  route: string;
  fresh?: boolean;                                // open it anew instead of as the user left it
  count?: (s: MyWorkSummary) => number;           // no count: the card shows none
  hint?: (s: MyWorkSummary) => string;
}

/**
 * My Work: landing page of the "user" role after login (pageGuard), with that role's daily activities as cards.
 * The route is not kept alive, so the counts are read again on every visit.
 */
@Component({
  selector: 'app-my-work',
  imports: [SharedModule],
  templateUrl: './my-work.html',
  styleUrl: './my-work.scss',
})
export class MyWork implements OnInit {
  summary: MyWorkSummary | null = null;
  loading = true;

  readonly sections: { title: string; cards: WorkCard[] }[] = [
    {
      title: 'My Work',
      cards: [
        {
          title: 'New Material Request', icon: 'pi pi-plus-circle', route: 'item-master-2',
          subtitle: 'Classify a material, fill in its attributes and submit it',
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
      ],
    },
    {
      title: 'Common',
      cards: [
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
      ],
    },
  ];

  constructor(private workflow: WorkflowService, private router: Router, private keepAlive: KeepAliveRouteStrategy) {}

  ngOnInit(): void {
    this.workflow.myWorkSummary().subscribe({
      next: s => { this.summary = s; this.loading = false; },
      error: () => this.loading = false,          // the cards still work; their counts show "–"
    });
  }

  open(card: WorkCard): void {
    // never the editor: it may hold changes that are not saved yet
    if (card.fresh) this.keepAlive.forget(card.route);
    this.router.navigate(['/', card.route]);
  }
}
