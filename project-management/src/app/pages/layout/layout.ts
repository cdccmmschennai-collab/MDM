import { Component, HostListener, OnDestroy } from '@angular/core';
import { KeepAliveRouteStrategy } from '../../services/keep-alive-route-strategy';
import { NavigationEnd, Router, RouterOutlet } from "@angular/router";
import { Subscription, filter } from 'rxjs';
import { MenuItem } from '../../services/menu.service';
import { PermissionService } from '../../services/permission.service';
import { AuthService } from '../../services/auth.service';
import { CommonModule } from '@angular/common';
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

  private routerSub: Subscription;

  constructor(private permissionService: PermissionService, private authService: AuthService, private router: Router,
    private loaderService: LoaderService,
    private keepAlive: KeepAliveRouteStrategy
  ) {
    this.isLoading$ = this.loaderService.isLoading$;
    this.activeRoute = PermissionService.routeOf(this.router.url);
    // keeps the highlight right on refresh, back/forward and deep links, not only on menu clicks
    this.routerSub = this.router.events
      .pipe(filter((e): e is NavigationEnd => e instanceof NavigationEnd))
      .subscribe(e => this.activeRoute = PermissionService.routeOf(e.urlAfterRedirects));
  }

  /**
   * Layout is destroyed whenever the user leaves the app shell (logout, session expiry,
   * /unauthorized). The router has already stored the open screen at this point, so clearing
   * here drops every kept screen and the next login always starts fresh.
   */
  ngOnDestroy(): void {
    this.routerSub.unsubscribe();
    this.keepAlive.clear();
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
    this.router.navigate([item.url], { state: { permissions: item.permissions } });
    this.closeMenus();
  }

  logout() {
    // clears tokens and cached role permissions, then goes to /login
    this.authService.logout();
  }

}
