import { Component, OnDestroy, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { MenuItem } from '../../services/menu.service';
import { PermissionService } from '../../services/permission.service';

/** One Workflow screen shown as a card. */
interface CardConfig {
  route: string;      // core_page.route of the screen (also its URL)
  icon: string;       // same PrimeIcon as the screen's own header
  subtitle: string;
}

interface SectionConfig {
  title: string;
  cards: CardConfig[];
}

interface WorkflowCard extends CardConfig {
  item: MenuItem;     // menu entry of the screen: name (title) and permissions
}

interface WorkflowSection {
  title: string;
  cards: WorkflowCard[];
}

/**
 * The Workflow screens, by section, in display order. Card titles come from the backend menu (the screen's own
 * name); only screens the user's role can view are shown, and a section with none of them is hidden.
 * Keep the routes in step with the Workflow group in layout.ts and the 'workflow' route's viewIfAny.
 */
const SECTIONS: SectionConfig[] = [
  {
    title: 'My Work',
    cards: [
      { route: 'my-requests', icon: 'pi pi-inbox', subtitle: 'Your drafts and change requests sent for approval' },
    ],
  },
  {
    title: 'Team Leader',
    cards: [
      { route: 'tl-dashboard', icon: 'pi pi-check-square', subtitle: "Review, approve or reject your team's requests" },
      { route: 'class-assignment', icon: 'pi pi-th-large', subtitle: "Assign your discipline's classes to your team" },
      { route: 'team-management', icon: 'pi pi-sitemap', subtitle: 'Teams, team leaders and members' },
    ],
  },
  {
    title: 'Project Manager',
    cards: [
      { route: 'pm-dashboard', icon: 'pi pi-verified', subtitle: 'Final approval of the requests the Team Leaders approved' },
    ],
  },
  {
    title: 'Audit & History',
    cards: [
      { route: 'workflow-history', icon: 'pi pi-history', subtitle: 'Every submission and decision, by date' },
      { route: 'user-history', icon: 'pi pi-users', subtitle: 'Logins, daily target, work done and hours, by user' },
    ],
  },
];

/** Workflow home: the Workflow screens as cards (opened by the Workflow header in the top menu). */
@Component({
  selector: 'app-workflow-home',
  imports: [SharedModule],
  templateUrl: './workflow-home.html',
  // the My Work page's own stylesheet first, so both pages always look the same
  styleUrls: ['../my-work/my-work.scss', './workflow-home.scss'],
})
export class WorkflowHome implements OnInit, OnDestroy {
  sections: WorkflowSection[] = [];
  /** false until the menu has loaded (the empty message is not shown before that) */
  loaded = false;

  private sub?: Subscription;

  constructor(private permissionService: PermissionService, private router: Router) {}

  ngOnInit(): void {
    // follows permission / menu reloads (also while the page is kept alive)
    this.sub = this.permissionService.menu$.subscribe(menu => {
      if (!menu) return;
      this.loaded = true;
      this.sections = WorkflowHome.build(menu);
    });
  }

  ngOnDestroy(): void {
    this.sub?.unsubscribe();
  }

  private static build(menu: MenuItem[]): WorkflowSection[] {
    const byRoute = new Map(menu.map(m => [(m.url || '').trim().toLowerCase(), m]));
    return SECTIONS
      .map(s => ({
        title: s.title,
        cards: s.cards
          .map(c => ({ ...c, item: byRoute.get(c.route) }))
          .filter((c): c is WorkflowCard => !!c.item && !!c.item.permissions?.view),
      }))
      .filter(s => s.cards.length > 0);
  }

  /** Same navigation as a top-menu click (Layout.navigateTo): the page opens in its own header tab. */
  open(card: WorkflowCard): void {
    this.router.navigate([card.item.url], { state: { permissions: card.item.permissions } });
  }

  trackRoute(_: number, card: WorkflowCard): string {
    return card.route;
  }
}
