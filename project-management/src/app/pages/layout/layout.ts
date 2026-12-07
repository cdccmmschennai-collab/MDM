import { Component, HostListener, OnDestroy } from '@angular/core';
import { KeepAliveRouteStrategy } from '../../services/keep-alive-route-strategy';
import { NavigationEnd, Router, RouterOutlet } from "@angular/router";
import { Subscription, filter } from 'rxjs';
import { MenuItem } from '../../services/menu.service';
import { PermissionService } from '../../services/permission.service';
import { AuthService } from '../../services/auth.service';
import { CommonModule, Location } from '@angular/common';
import { ButtonModule } from 'primeng/button';
import { ToastModule } from "primeng/toast";
import { LoaderService } from '../../services/loader.service';
import { ProgressSpinnerModule } from 'primeng/progressspinner';
import { PopoverModule } from 'primeng/popover';

interface MenuGroup {
  label: string;
  icon: string;
  items: MenuItem[];
}

/**
 * Top navigation: the four main menus and the routes under each one, in display order.
 * Item labels come from the backend menu (/api/user-menu/), so only pages the user is
 * permitted to view appear, and a menu with no permitted pages is hidden.
 */
const MENU_GROUPS: { label: string; icon: string; routes: string[] }[] = [
  {
    label: 'Master', icon: 'pi pi-database', routes: [
      'uoms', 'attributes', 'manufacturer-details', 'discipline', 'value-master',
      'manufacturer-reference', 'noun-master', 'modifier-master', 'classification-value',
      'classification-master', 'material-group', 'item-source', 'data-source',
    ],
  },
  { label: 'Search', icon: 'pi pi-search', routes: ['advanced-search', 'item-search'] },
  {
    label: 'Project', icon: 'pi pi-briefcase', routes: [
      'project-configuration', 'report', 'user-management', 'role-permissions', 'login-history',
    ],
  },
  { label: 'Material Enrichment', icon: 'pi pi-box', routes: ['item-master', 'item-master-2'] },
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
  name: string;    // menu name of the page
}

/** Open header tabs for this browser tab, kept across a refresh (cleared when the session ends). */
const TABS_STORAGE_KEY = 'app-page-tabs';

@Component({
  selector: 'app-layout',
  imports: [RouterOutlet, CommonModule, ButtonModule, ToastModule, ProgressSpinnerModule, PopoverModule],
  templateUrl: './layout.html',
  styleUrl: './layout.scss',
})
export class Layout implements OnDestroy {

  isLoading$!: any;

  menuItems: MenuItem[] = [];
  menuGroups: MenuGroup[] = [];

  /** Route of the page on screen (first URL segment); drives the orange highlight. */
  activeRoute = '';
  /** Label of the open dropdown, or null when all are closed. */
  openGroup: string | null = null;
  /** Small screens: menus collapse behind the hamburger button. */
  mobileOpen = false;

  // top-right profile menu
  profile: { name: string; initial: string; role: string | null; loginAt: string | null } | null = null;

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

  constructor(private permissionService: PermissionService, private authService: AuthService, private router: Router,
    private loaderService: LoaderService,
    private keepAlive: KeepAliveRouteStrategy,
    private location: Location
  ) {
    this.isLoading$ = this.loaderService.isLoading$;
    this.tabs = this.readTabs();
    this.activeRoute = PermissionService.routeOf(this.router.url);
    this.openTab(this.activeRoute);
    // keeps the highlight right on refresh, back/forward and deep links, not only on menu clicks
    this.routerSub = this.router.events
      .pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd))
      .subscribe(e => {
        this.activeRoute = PermissionService.routeOf(e.urlAfterRedirects);
        this.openTab(this.activeRoute);   // every page the user reaches gets (or selects) its tab
      });
  }

  /**
   * Layout is destroyed whenever the user leaves the app shell (logout, session expiry,
   * /unauthorized). The router has already stored the open screen at this point, so clearing
   * here drops every kept screen and the next login always starts fresh.
   */
  ngOnDestroy(): void {
    this.routerSub.unsubscribe();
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

  /** Adds a tab for the page (if it has none) after the existing ones. */
  private openTab(route: string): void {
    route = (route || '').toLowerCase();
    if (!route || route === 'login' || route === 'unauthorized') return;
    if (!this.tabs.some(t => t.route === route)) {
      this.tabs = [...this.tabs, { route, name: this.tabName(route) }];
      this.saveTabs();
    }
  }

  isTabActive(tab: PageTab): boolean {
    return tab.route === this.activeRoute.toLowerCase();
  }

  /** Shows a tab's page as the user left it. */
  selectTab(tab: PageTab): void {
    if (this.isTabActive(tab)) return;
    const item = this.menuItems.find(m => (m.url || '').trim().toLowerCase() === tab.route);
    this.router.navigate([tab.route], item ? { state: { permissions: item.permissions } } : undefined);
  }

  /**
   * Closes a tab and discards its page (unsaved work on it is dropped; opening it again starts fresh).
   * Closing the page on screen shows the tab next to it first. The last tab cannot be closed.
   */
  closeTab(tab: PageTab, event: Event): void {
    event.stopPropagation();
    if (this.tabs.length <= 1) return;
    const index = this.tabs.findIndex(t => t.route === tab.route);
    const remove = () => {
      this.tabs = this.tabs.filter(t => t.route !== tab.route);
      this.saveTabs();
      this.keepAlive.forget(tab.route);
    };
    if (!this.isTabActive(tab)) {
      remove();
      return;
    }
    const next = this.tabs[index + 1] ?? this.tabs[index - 1];
    const item = this.menuItems.find(m => (m.url || '').trim().toLowerCase() === next.route);
    // navigate first: the closing page is then detached by the router and can be destroyed
    this.router.navigate([next.route], item ? { state: { permissions: item.permissions } } : undefined)
      .then(ok => { if (ok) remove(); });
  }

  private readTabs(): PageTab[] {
    try {
      const raw = sessionStorage.getItem(TABS_STORAGE_KEY);
      const tabs = raw ? JSON.parse(raw) : [];
      return Array.isArray(tabs) ? tabs.filter(t => t && typeof t.route === 'string' && typeof t.name === 'string') : [];
    } catch {
      return [];
    }
  }

  private saveTabs(): void {
    try { sessionStorage.setItem(TABS_STORAGE_KEY, JSON.stringify(this.tabs)); } catch { /* storage full / blocked */ }
  }

  ngOnInit(): void {
    const apply = {
      next: (data: MenuItem[]) => {
        // An empty answer means the refresh failed: keep the menu already shown
        if (!data.length && this.menuItems.length) return;
        // Hidden from the menu only (matched by route, so renaming a menu entry in the
        // database does not bring it back); the backend menu and the pages themselves are unchanged.
        // attributevalues = Attribute Values Units, item-category = Item Category,
        // manufacturer-profile = Manufacturer Profile, template-master = Template Master,
        // long-text-search = Long Text Search
        const HIDDEN_ROUTES = ['attributevalues', 'manufacturer-profile', 'item-category', 'template-master', 'long-text-search'];
        this.menuItems = data.filter(m => !HIDDEN_ROUTES.includes((m.url || '').trim().toLowerCase()));
        this.menuGroups = this.buildGroups(this.menuItems);
        // tab names follow the menu (also renamed screens)
        this.tabs = this.tabs.map(t => ({ ...t, name: this.tabName(t.route) }));
        this.saveTabs();
      },
      error: (err: unknown) => console.error('Menu load failed:', err)
    };
    // 1. the menu saved for this session shows at once;
    // 2. then it is fetched again once per app load, so renamed screens (e.g. Material Enrichment)
    //    and permission changes appear on a browser refresh without logging out
    this.permissionService.load().subscribe(apply);
    this.permissionService.load(true).subscribe(apply);
    this.loadProfile();
  }

  private buildGroups(items: MenuItem[]): MenuGroup[] {
    const byRoute = new Map(items.map(m => [(m.url || '').trim().toLowerCase(), m]));
    return MENU_GROUPS
      .map(g => ({
        label: g.label,
        icon: g.icon,
        items: g.routes.map(r => byRoute.get(r)).filter((m): m is MenuItem => !!m),
      }))
      .filter(g => g.items.length > 0);
  }

  isGroupActive(group: MenuGroup): boolean {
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

  private loadProfile(): void {
    this.authService.me().subscribe({
      next: (me) => {
        const name = [me.first_name, me.last_name].filter(Boolean).join(' ') || me.username || '';
        this.profile = {
          name,
          initial: (name.trim().charAt(0) || '?').toUpperCase(),
          role: me.role,
          loginAt: me.last_login,
        };
      },
      error: (err) => console.error('Profile load failed:', err)
    });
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
