import { Component, OnDestroy, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { MenuItem } from '../../services/menu.service';
import { PermissionService } from '../../services/permission.service';
import { CardConfig, WORKFLOW_SECTIONS } from '../../services/workflow-sections';

interface WorkflowCard extends CardConfig {
  item: MenuItem;     // menu entry of the screen: name (title) and permissions
}

interface WorkflowSection {
  title: string;
  cards: WorkflowCard[];
}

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
    return WORKFLOW_SECTIONS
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
