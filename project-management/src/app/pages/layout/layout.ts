import { Component, HostListener, OnDestroy } from '@angular/core';
import { KeepAliveRouteStrategy } from '../../services/keep-alive-route-strategy';
import { NavigationEnd, Router, RouterOutlet } from "@angular/router";
import { Subscription, filter, map, switchMap } from 'rxjs';
import { MenuItem } from '../../services/menu.service';
import { PermissionService } from '../../services/permission.service';
import { AuthService } from '../../services/auth.service';
import { AccountService, initials } from '../../services/account.service';
import { CommonModule, Location } from '@angular/common';
import { ButtonModule } from 'primeng/button';
import { ToastModule } from "primeng/toast";
import { LoaderService } from '../../services/loader.service';
import { MASTER_OLD_ROUTES, isHiddenRoute } from '../../services/hidden-routes';
import { ProgressSpinnerModule } from 'primeng/progressspinner';
import { PopoverModule } from 'primeng/popover';
import { NotificationBell } from '../../shared/notification-bell/notification-bell';

interface MenuGroup {
  label: string;
  icon: string;
  items: MenuItem[];
  /** one-page header (Report): clicking it opens the page directly, no dropdown */
  direct?: boolean;
  /** header with a home page of its own (Workflow): clicking it opens that page (cards), no dropdown */
  home?: string;
}

/**
 * Top navigation: the four main menus and the routes under each one, in display order.
 * Item labels come from the backend menu (/api/user-menu/), so only pages the user is
 * permitted to view appear, and a menu with no permitted pages is hidden.
 */
const MENU_GROUPS: { label: string; icon: string; routes: string[]; direct?: boolean; home?: string }[] = [
  // landing dashboard of the "user" role (pages/my-work); no other role has it in its menu
  { label: 'My Work', icon: 'pi pi-home', routes: ['my-work'], direct: true },
  // "Master Old" (the former "Master" menu) is hidden: its routes are in HIDDEN_ROUTES (services/hidden-routes.ts),
  // so the group never has items and is not shown.
  { label: 'Master Old', icon: 'pi pi-database', routes: MASTER_OLD_ROUTES },
  // the former "Master 1" menu
  { label: 'Master', icon: 'pi pi-database', routes: ['uom-master-1', 'attribute-master-1', 'discipline-1', 'value-master-1', 'noun-master-1', 'modifier-master-1', 'material-group-1', 'item-source-1', 'data-source-1', 'manufacturer-details-1', 'manufacturer-reference-1', 'classification-value-1', 'classification-master-1'] },
  { label: 'Search', icon: 'pi pi-search', routes: ['advanced-search', 'item-search'] },
  {
    label: 'Project', icon: 'pi pi-briefcase', routes: [
      'project-configuration', 'user-management', 'role-permissions', 'login-history',
    ],
  },
  { label: 'Material Enrichment', icon: 'pi pi-box', routes: ['item-master', 'item-master-2'] },
  // Employee -> Team Leader approval: shown only with at least one permitted screen (team members, TLs, admins).
  // Clicking it opens the Workflow home page (pages/workflow-home), which shows these screens as cards.
  { label: 'Workflow', icon: 'pi pi-check-square', routes: ['my-requests', 'tl-dashboard', 'pm-dashboard', 'class-assignment', 'team-management', 'workflow-history', 'user-history'], home: 'workflow' },
  // main header of its own (was under Project): opens the Report page directly
  { label: 'Report', icon: 'pi pi-chart-bar', routes: ['report'], direct: true },
];

/** Top navigation of Project 1101 (MM Auto Generate). */
const AUTO_PROJECT_MENU_GROUPS: typeof MENU_GROUPS = [
  { label: 'My Work', icon: 'pi pi-home', routes: ['enrichment-queue', 'item-master-2', 'my-drafts', 'all-drafts', 'submitted-items', 'my-status', 'daily-production'] },
  { label: 'Master', icon: 'pi pi-database', routes: ['uom-master-1', 'attribute-master-1', 'discipline-1', 'value-master-1', 'noun-master-1', 'modifier-master-1', 'material-group-1', 'data-source-1', 'manufacturer-details-1', 'manufacturer-reference-1', 'class-master'] },
  { label: 'Search', icon: 'pi pi-search', routes: ['advanced-search', 'item-search'] },
];

/**
 * Menu targets that open in a new browser tab when chosen from these pages (so the work on the current
 * page stays open); every other menu click navigates in place as before. Routes are lower-case.
 * from: ['*'] = any page. to: ['*'] = every menu page except the 'from' pages themselves.
 * The page already on screen never opens a second tab (clicking it behaves as before).
 * Only top-menu clicks use this; login / logout / error redirects always stay in the same tab.
 */
const NEW_TAB_RULES: { from: string[]; to: string[] }[] = [
  // none: menu pages now open as tabs in the header (see PageTab), in the same browser tab
];

/** A page open as a tab in the header bar (under the menus). */
interface PageTab {
  route: string;   // first URL segment, lower-case (same as activeRoute)
  name: string;    // menu name of the page (plus the copy number below)
  /** URL path of the tab ('item-master-2' or 'item-master-2/<id>'); missing on tabs saved before = route */
  path?: string;
  /** 2, 3, ... for another copy of the same screen (Material Enrichment Update opened for another material) */
  copy?: number;
}

/**
 * Pages that share ONE header tab: opening any of them (menu, link, Previous / Next ...) shows it in that tab
 * instead of adding another one. Material Enrichment (item-master) and Material Enrichment Update (item-master-2).
 * Each page keeps its own screen (KeepAliveRouteStrategy), so switching between them in the tab loses nothing.
 * Extra copies opened for another material (item-master-2/<id>, the ↗ in the Material Code list) stay separate tabs.
 */
const SHARED_TAB_ROUTES: string[][] = [
  ['item-master', 'item-master-2'],
];

/**
 * Menu items with a ↗ icon that opens ANOTHER copy of the page in a new header tab (route <page>/<id>), while
 * the user is on that page; the copy on screen and its unsaved changes stay under their own tab.
 */
const OPEN_COPY_ROUTES = ['item-master-2'];

/** Open header tabs for this browser tab, kept across a refresh (cleared when the session ends). */
const TABS_STORAGE_KEY = 'app-page-tabs';

@Component({
  selector: 'app-layout',
  imports: [RouterOutlet, CommonModule, ButtonModule, ToastModule, ProgressSpinnerModule, PopoverModule, NotificationBell],
  templateUrl: './layout.html',
  styleUrl: './layout.scss',
})
export class Layout implements OnDestroy {

  isLoading$!: any;

  menuItems: MenuItem[] = [];
  menuGroups: MenuGroup[] = [];

  /** Route of the page on screen (first URL segment); drives the orange highlight. */
  activeRoute = '';
  /** URL path of the page on screen (no query): tells copies of the same screen apart in the header tabs. */
  activePath = '';
  /** Project 1101: its own menu, no approval workflow (and none of its notifications). */
  autoProject = false;
  /** Label of the open dropdown, or null when all are closed. */
  openGroup: string | null = null;
  /** Small screens: menus collapse behind the hamburger button. */
  mobileOpen = false;

  // top-right profile menu
  profile: { name: string; initials: string; employeeId: string | null } | null = null;

  // ---------- full screen (top-right <> toggle; the whole app, so it works on every page) ----------

  readonly fullscreenSupported = typeof document !== 'undefined' && !!document.fullscreenEnabled;
  isFullscreen = typeof document !== 'undefined' && !!document.fullscreenElement;

  toggleFullscreen(): void {
    const request = document.fullscreenElement
      ? document.exitFullscreen()
      : document.documentElement.requestFullscreen();
    request.catch(err => console.warn('Full screen not available:', err));
  }

  /** Keeps the icon/tooltip right however full screen ends (button, Esc, F11 exit, browser UI). */
  @HostListener('document:fullscreenchange')
  onFullscreenChange(): void {
    this.isFullscreen = !!document.fullscreenElement;
  }

  /** Pages open as tabs in the header, in the order they were opened. */
  tabs: PageTab[] = [];

  private routerSub: Subscription;
  private accountSub: Subscription;

  constructor(private permissionService: PermissionService, private authService: AuthService, private router: Router,
    private loaderService: LoaderService,
    private keepAlive: KeepAliveRouteStrategy,
    private location: Location,
    accounts: AccountService
  ) {
    this.accountSub = accounts.changed$.subscribe(() => this.loadProfile());   // name changed in Settings
    this.isLoading$ = this.loaderService.isLoading$;
    this.autoProject = this.authService.isAutoProject();
    this.tabs = this.readTabs();
    this.activeRoute = PermissionService.routeOf(this.router.url);
    this.activePath = Layout.pathOf(this.router.url);
    this.openTab(this.activeRoute, this.activePath);
    // keeps the highlight right on refresh, back/forward and deep links, not only on menu clicks
    this.routerSub = this.router.events
      .pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd))
      .subscribe(e => {
        this.activeRoute = PermissionService.routeOf(e.urlAfterRedirects);
        this.activePath = Layout.pathOf(e.urlAfterRedirects);
        this.openTab(this.activeRoute, this.activePath);   // every page the user reaches gets (or selects) its tab
      });
  }

  /**
   * Layout is destroyed whenever the user leaves the app shell (logout, session expiry,
   * /unauthorized). The router has already stored the open screen at this point, so clearing
   * here drops every kept screen and the next login always starts fresh.
   */
  ngOnDestroy(): void {
    this.routerSub.unsubscribe();
    this.accountSub.unsubscribe();
    this.keepAlive.clear();
    this.tabs = [];
    sessionStorage.removeItem(TABS_STORAGE_KEY);
  }

  // ---------- header tabs (one per opened page; switching keeps each page's state, see KeepAliveRouteStrategy) ----------

  /** Menu name of a route ('uoms' -> 'UOM'); falls back to the route itself until the menu has loaded. */
  private tabName(route: string): string {
    const item = this.menuItems.find(m => (m.url || '').trim().toLowerCase() === route);
    if (item?.name) return item.name;
    return route.replace(/-/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
  }

  /** URL path without query / fragment / leading slash: '/item-master-2/k3?item=1' -> 'item-master-2/k3'. */
  private static pathOf(url: string): string {
    return (url || '').split('?')[0].split('#')[0].replace(/^\/+|\/+$/g, '');
  }

  private static tabPath(tab: PageTab): string {
    return tab.path || tab.route;
  }

  /** Tab label: menu name, plus the copy number for another copy of the same screen ("Material Enrichment Update 2"). */
  private tabLabel(route: string, copy?: number): string {
    return copy ? `${this.tabName(route)} ${copy}` : this.tabName(route);
  }

  /** Adds a tab for the page (if it has none) after the existing ones. */
  /** Pages sharing a header tab with this route (itself included). */
  private static sharedRoutes(route: string): string[] {
    return SHARED_TAB_ROUTES.find(g => g.includes(route)) ?? [route];
  }

  private openTab(route: string, path?: string): void {
    route = (route || '').toLowerCase();
    if (!route || route === 'login' || route === 'unauthorized') return;
    path = path || route;
    if (this.tabs.some(t => Layout.tabPath(t) === path)) return;
    // a page sharing its tab (Material Enrichment <-> Material Enrichment Update): show it in that tab, no new tab
    if (path === route) {
      const shared = Layout.sharedRoutes(route);
      const index = this.tabs.findIndex(t => shared.includes(t.route) && Layout.tabPath(t) === t.route);
      if (index >= 0) {
        this.tabs = this.tabs.map((t, i) => i === index ? { route, path, name: this.tabLabel(route) } : t);
        this.saveTabs();
        return;
      }
    }
    // another copy of a screen already open (item-master-2/<id>): smallest free number from 2
    let copy: number | undefined;
    if (path !== route) {
      const used = new Set(this.tabs.filter(t => t.route === route).map(t => t.copy || 1));
      copy = 2;
      while (used.has(copy)) copy++;
    }
    this.tabs = [...this.tabs, { route, path, copy, name: this.tabLabel(route, copy) }];
    this.saveTabs();
  }

  isTabActive(tab: PageTab): boolean {
    return Layout.tabPath(tab) === this.activePath;
  }

  /** Shows a tab's page as the user left it. */
  selectTab(tab: PageTab): void {
    if (this.isTabActive(tab)) return;
    this.goToTab(tab);
  }

  private goToTab(tab: PageTab): Promise<boolean> {
    const item = this.menuItems.find(m => (m.url || '').trim().toLowerCase() === tab.route);
    return this.router.navigateByUrl('/' + Layout.tabPath(tab), item ? { state: { permissions: item.permissions } } : undefined);
  }

  /**
   * Closes a tab and discards its page (unsaved work on it is dropped; opening it again starts fresh).
   * Closing the page on screen shows the tab next to it first. The last tab cannot be closed.
   */
  closeTab(tab: PageTab, event: Event): void {
    event.stopPropagation();
    if (this.tabs.length <= 1) return;
    const path = Layout.tabPath(tab);
    const index = this.tabs.findIndex(t => Layout.tabPath(t) === path);
    const remove = () => {
      this.tabs = this.tabs.filter(t => Layout.tabPath(t) !== path);
      this.saveTabs();
      // a shared tab holds the screens of all its pages: closing it discards each of them
      const pages = path === tab.route ? Layout.sharedRoutes(tab.route) : [path];
      pages.forEach(p => this.keepAlive.forget(p));
    };
    if (!this.isTabActive(tab)) {
      remove();
      return;
    }
    const next = this.tabs[index + 1] ?? this.tabs[index - 1];
    // navigate first: the closing page is then detached by the router and can be destroyed
    this.goToTab(next).then(ok => { if (ok) remove(); });
  }

  private readTabs(): PageTab[] {
    try {
      const raw = sessionStorage.getItem(TABS_STORAGE_KEY);
      const tabs = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(tabs)) return [];
      const valid: PageTab[] = tabs.filter(t => t && typeof t.route === 'string' && typeof t.name === 'string');
      // tabs saved before pages shared a tab: keep only the first one of each shared group
      const seen = new Set<string>();
      return valid.filter(t => {
        if ((t.path || t.route) !== t.route) return true;   // a copy (item-master-2/<id>) is always its own tab
        const group = Layout.sharedRoutes(t.route)[0];
        if (seen.has(group)) return false;
        seen.add(group);
        return true;
      });
    } catch {
      return [];
    }
  }

  private saveTabs(): void {
    try { sessionStorage.setItem(TABS_STORAGE_KEY, JSON.stringify(this.tabs)); } catch { /* storage full / blocked */ }
  }

  ngOnInit(): void {
    const apply = {
      next: ([data, hiddenMenus]: [MenuItem[], string[]]) => {
        // An empty answer means the refresh failed: keep the menu already shown
        if (!data.length && this.menuItems.length) return;
        // Hidden from the menu only (see services/hidden-routes.ts): the backend menu and the pages are unchanged
        this.menuItems = data.filter(m => !isHiddenRoute(m.url)).map(Layout.displayItem);
        this.menuGroups = this.buildGroups(this.menuItems, hiddenMenus);
        // tab names follow the menu (also renamed screens)
        this.tabs = this.tabs.map(t => ({ ...t, name: this.tabLabel(t.route, t.copy) }));
        this.saveTabs();
      },
      error: (err: unknown) => console.error('Menu load failed:', err)
    };
    // 1. the menu saved for this session shows at once;
    // 2. then it is fetched again once per app load, so renamed screens (e.g. Material Enrichment)
    //    and permission changes appear on a browser refresh without logging out
    const withHidden = switchMap((data: MenuItem[]) =>
      this.permissionService.hiddenMenus().pipe(map((hidden): [MenuItem[], string[]] => [data, hidden])));
    this.permissionService.load().pipe(withHidden).subscribe(apply);
    this.permissionService.load(true).pipe(withHidden).subscribe(apply);
    this.loadProfile();
  }

  /**
   * Master menu screens (routes '<name>-1') are shown without the old " 1" ("UOM Master 1" -> "UOM Master"),
   * also while a server still has the old page names (before migration 0026_rename_master_menus). Display only:
   * routes and permissions are unchanged; other names are returned as they are.
   */
  private static displayItem(item: MenuItem): MenuItem {
    const route = (item.url || '').trim().toLowerCase();
    if (!route.endsWith('-1') || !/ 1$/.test(item.name || '')) return item;
    return { ...item, name: item.name.replace(/ 1$/, '') };
  }

  private buildGroups(items: MenuItem[], hiddenMenus: string[]): MenuGroup[] {
    const byRoute = new Map(items.map(m => [(m.url || '').trim().toLowerCase(), m]));
    return (this.autoProject ? AUTO_PROJECT_MENU_GROUPS : MENU_GROUPS)
      .filter(g => !hiddenMenus.includes(g.label))   // the "user" role (PermissionService.hiddenMenus)
      .map(g => ({
        label: g.label,
        icon: g.icon,
        items: g.routes.map(r => byRoute.get(r)).filter((m): m is MenuItem => !!m),
        direct: g.direct,
        home: g.home,
      }))
      .filter(g => g.items.length > 0);
  }

  /** Header button: a one-page header (Report) opens its page; the others open / close their dropdown. */
  onGroupClick(group: MenuGroup, event: Event): void {
    if (group.home) {
      event.stopPropagation();
      this.router.navigate(['/', group.home]);
      this.closeMenus();
      return;
    }
    if (group.direct && group.items.length) {
      event.stopPropagation();
      this.navigateTo(group.items[0]);
      return;
    }
    this.toggleGroup(group.label, event);
  }

  isGroupActive(group: MenuGroup): boolean {
    if (group.home && group.home === this.activeRoute.toLowerCase()) return true;
    return group.items.some(m => this.isItemActive(m));
  }

  isItemActive(item: MenuItem): boolean {
    return (item.url || '').trim().toLowerCase() === this.activeRoute.toLowerCase();
  }

  toggleGroup(label: string, event: Event): void {
    event.stopPropagation();
    this.openGroup = this.openGroup === label ? null : label;
  }

  toggleMobile(event: Event): void {
    event.stopPropagation();
    this.mobileOpen = !this.mobileOpen;
    if (!this.mobileOpen) this.openGroup = null;
  }

  /** Clicks outside the menu bar close the open dropdown. */
  @HostListener('document:click', ['$event'])
  onDocumentClick(event: MouseEvent): void {
    const target = event.target as HTMLElement | null;
    if (target?.closest('.topnav') || target?.closest('.topbar-burger')) return;
    this.closeMenus();
  }

  @HostListener('document:keydown.escape')
  onEscape(): void {
    this.closeMenus();
  }

  private closeMenus(): void {
    this.openGroup = null;
    this.mobileOpen = false;
  }

  openAccountPage(route: 'my-profile' | 'account-settings'): void {
    this.router.navigate(['/', route]);
  }

  private loadProfile(): void {
    this.authService.me().subscribe({
      next: (me) => {
        const name = [me.first_name, me.last_name].filter(Boolean).join(' ') || me.username || '';
        this.profile = {
          name,
          initials: initials(name),
          employeeId: me.employee_id ?? null,
        };
      },
      error: (err) => console.error('Profile load failed:', err)
    });
  }

  /** ↗ after the menu item: shown for OPEN_COPY_ROUTES while that page (or a copy of it) is on screen. */
  canOpenCopy(item: MenuItem): boolean {
    const route = (item.url || '').trim().toLowerCase();
    return OPEN_COPY_ROUTES.includes(route) && this.activeRoute.toLowerCase() === route;
  }

  /** Opens another, empty copy of the page in a new header tab ("Material Enrichment Update 2", 3, ...). */
  openCopy(item: MenuItem, event: Event): void {
    event.stopPropagation();   // not the menu item's own click (that keeps using the existing tab)
    event.preventDefault();
    const route = (item.url || '').trim().toLowerCase();
    this.router.navigate(['/' + route, Date.now().toString(36)], { state: { permissions: item.permissions } });
    this.closeMenus();
  }

  navigateTo(item: MenuItem) {
    if (this.opensInNewTab(item) && this.openInNewTab(item)) {
      this.closeMenus();
      return;
    }
    this.router.navigate([item.url], { state: { permissions: item.permissions } });
    this.closeMenus();
  }

  /** True when NEW_TAB_RULES says this menu item opens in a new tab from the page on screen. */
  private opensInNewTab(item: MenuItem): boolean {
    const from = this.activeRoute.toLowerCase();
    const to = (item.url || '').trim().toLowerCase();
    if (to === from) return false;   // page already on screen: same tab, as before
    return NEW_TAB_RULES.some(r => (r.from.includes('*') || r.from.includes(from)) &&
      (r.to.includes(to) || (r.to.includes('*') && !r.from.includes(to))));
  }

  /**
   * Opens the item's page in a new browser tab; false if the browser blocked it (caller then navigates in place).
   * Opened by script WITHOUT 'noopener' on purpose: the browser then copies this tab's sessionStorage (login
   * tokens, cached permissions) into the new tab, so it opens already logged in.
   */
  private openInNewTab(item: MenuItem): boolean {
    const url = this.location.prepareExternalUrl(this.router.serializeUrl(this.router.createUrlTree([item.url])));
    return !!window.open(url, '_blank');
  }

  logout() {
    // clears tokens and cached role permissions, then goes to /login
    this.authService.logout();
  }

}
