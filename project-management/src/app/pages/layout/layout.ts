import { Component, OnDestroy } from '@angular/core';
import { KeepAliveRouteStrategy } from '../../services/keep-alive-route-strategy';
import { Router, RouterOutlet } from "@angular/router";
import { MenuItem } from '../../services/menu.service';
import { PermissionService } from '../../services/permission.service';
import { AuthService } from '../../services/auth.service';
import { BrowserModule } from '@angular/platform-browser';
import { CommonModule } from '@angular/common';
import { ButtonModule } from 'primeng/button';
import { Toast, ToastModule } from "primeng/toast";
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { LoaderService } from '../../services/loader.service';
import { ProgressSpinnerModule } from 'primeng/progressspinner';
import { PopoverModule } from 'primeng/popover';

@Component({
  selector: 'app-layout',
  imports: [RouterOutlet, CommonModule, ButtonModule, ToastModule,ProgressSpinnerModule, PopoverModule],
  templateUrl: './layout.html',
  styleUrl: './layout.scss',
})
export class Layout implements OnDestroy {

  isLoading$!: any;

  menuItems: MenuItem[] = [];

  selectedMenu?: MenuItem;
  isCollapsed = false;

  // top-right profile menu
  profile: { name: string; initial: string; role: string | null; loginAt: string | null } | null = null;

  constructor(private permissionService: PermissionService, private authService: AuthService, private router: Router,
    private sanitizer: DomSanitizer,
    private loaderService: LoaderService,
    private keepAlive: KeepAliveRouteStrategy
  ) {
    this.isLoading$ = this.loaderService.isLoading$;
  }

  /**
   * Layout is destroyed whenever the user leaves the app shell (logout, session expiry,
   * /unauthorized). The router has already stored the open screen at this point, so clearing
   * here drops every kept screen and the next login always starts fresh.
   */
  ngOnDestroy(): void {
    this.keepAlive.clear();
  }

  ngOnInit(): void {
    this.permissionService.load().subscribe({
      next: (data) => { 
        // Hidden from the sidebar only (matched by route, so renaming a menu entry in the
        // database does not bring it back); the backend menu and the pages themselves are unchanged.
        // attributevalues = Attribute Values Units, item-category = Item Category,
        // manufacturer-profile = Manufacturer Profile, template-master = Template Master,
        // long-text-search = Long Text Search
        const HIDDEN_ROUTES = ['attributevalues', 'manufacturer-profile', 'item-category', 'template-master', 'long-text-search'];
        this.menuItems = data.filter(m => !HIDDEN_ROUTES.includes((m.url || '').trim().toLowerCase()));
        this.menuItems = this.menuItems.map(item => ({
      ...item,
      iconSvg: this.sanitizer.bypassSecurityTrustHtml('<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" class="lucide lucide-package"><path d="M11 21.73a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73z"></path><path d="M12 22V12"></path><polyline points="3.29 7 12 12 20.71 7"></polyline><path d="m7.5 4.27 9 5.15"></path></svg>')
    }));
      this.selectedMenu = this.menuItems.find(m=>m.url==this.router.url.split('/')[1])      
      },
      error: (err) => console.error('Menu load failed:', err)
    });
    this.loadProfile();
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
    this.selectedMenu = item;
    this.router.navigate([item.url], { state: { permissions: item.permissions } });
  }

  logout() {
    // clears tokens and cached role permissions, then goes to /login
    this.authService.logout();
  }

toggleSidebar(){
 this.isCollapsed = !this.isCollapsed;
}

}
