import { Component, ElementRef, Input, OnDestroy, OnInit } from '@angular/core';
import { Router } from '@angular/router';
import { Subscription, combineLatest, filter, map, switchMap } from 'rxjs';
import { SharedModule } from '../shared-module';
import { AuthService } from '../../services/auth.service';
import { HomeScroll } from '../../services/home-scroll';
import { MenuItem } from '../../services/menu.service';
import { PermissionService } from '../../services/permission.service';
import {
  HOME_ORDER, MENU_TILES, MY_WORK, MenuGroup, OPEN_COPY_ROUTES, TABS_STORAGE_KEY, buildMenuGroups, routeOfItem, visibleItems,
} from '../../services/menu-groups';

interface MenuTile {
  route: string;
  item: MenuItem;
  icon: string;
  subtitle: string;
  canOpenCopy: boolean;
}

interface MenuSection {
  label: string;
  tiles: MenuTile[];
}

/**
 * The menu sections of the Home page (Master, Search, Workflow ...), one below the other: a heading and a tile per screen.
 * The same sections, names and permissions as the top bar (services/menu-groups.ts).
 */
@Component({
  selector: 'app-menu-sections',
  imports: [SharedModule],
  templateUrl: './menu-sections.html',
  // the My Work tiles
  styleUrls: ['../../pages/my-work/my-work.scss', '../../pages/my-work/my-work-tiles.scss', './menu-sections.scss'],
})
export class MenuSections implements OnInit, OnDestroy {
  /** The page shows My Work itself, above. */
  @Input() withoutMyWork = false;

  sections: MenuSection[] = [];
  loaded = false;

  private subs = new Subscription();

  constructor(private permissions: PermissionService, private auth: AuthService, private router: Router,
    private scroll: HomeScroll, private host: ElementRef<HTMLElement>) {}

  ngOnInit(): void {
    // follows menu / permission reloads
    this.subs.add(this.permissions.menu$.pipe(
      filter((menu): menu is MenuItem[] => !!menu),
      switchMap(menu => this.permissions.hiddenMenus().pipe(
        map(hidden => buildMenuGroups(visibleItems(menu), hidden, this.auth.isAutoProject())))),
    ).subscribe(groups => {
      this.sections = this.build(groups);
      this.loaded = true;
      this.scrollTo(this.scroll.section$.value);
    }));
    this.subs.add(this.scroll.section$.subscribe(label => { if (this.loaded) this.scrollTo(label); }));
  }

  ngOnDestroy(): void {
    this.subs.unsubscribe();
  }

  private build(groups: MenuGroup[]): MenuSection[] {
    const place = (g: MenuGroup) => { const i = HOME_ORDER.indexOf(g.label); return i < 0 ? HOME_ORDER.length : i; };
    return groups.filter(g => !this.withoutMyWork || g.label !== MY_WORK).sort((a, b) => place(a) - place(b)).map(g => ({
      label: g.label,
      tiles: g.items
        .map(item => {
          const route = routeOfItem(item);
          return {
            route, item, icon: MENU_TILES[route]?.icon ?? 'pi pi-file', subtitle: MENU_TILES[route]?.subtitle ?? '',
            canOpenCopy: OPEN_COPY_ROUTES.includes(route) && MenuSections.isOpen(route),
          };
        }),
    })).filter(s => s.tiles.length > 0);
  }

  private scrollTo(label: string | null): void {
    if (!label) return;
    this.scroll.section$.next(null);
    // once the sections are rendered
    setTimeout(() => this.host.nativeElement.querySelector(`[data-section="${label}"]`)?.scrollIntoView({ block: 'start' }));
  }

  /** Is the page open in a header tab? */
  private static isOpen(route: string): boolean {
    try {
      const tabs = JSON.parse(sessionStorage.getItem(TABS_STORAGE_KEY) || '[]');
      return Array.isArray(tabs) && tabs.some(t => t?.route === route);
    } catch {
      return false;
    }
  }

  /** A screen opens as from the top bar (Layout.navigateTo), in its own header tab. */
  open(tile: MenuTile): void {
    this.router.navigate([tile.item.url], { state: { permissions: tile.item.permissions } });
  }

  /** ↗: another, empty copy of the page in a new header tab ("Material Enrichment Update 2", 3, ...). */
  openCopy(tile: MenuTile): void {
    this.router.navigate(['/' + tile.route, Date.now().toString(36)], { state: { permissions: tile.item.permissions } });
  }

  trackLabel(_: number, section: MenuSection): string { return section.label; }
  trackRoute(_: number, tile: MenuTile): string { return tile.route; }
}
