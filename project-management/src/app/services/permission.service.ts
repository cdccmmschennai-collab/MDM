import { Injectable } from '@angular/core';
import { BehaviorSubject, Observable, of } from 'rxjs';
import { catchError, map, shareReplay, switchMap, tap } from 'rxjs/operators';
import { MenuItem, MenuService, Permission } from './menu.service';
import { USER_ROLE_HIDDEN_MENUS } from './hidden-routes';

export type PermissionAction = keyof Permission; // 'view' | 'create' | 'edit' | 'delete' | 'export'

const STORAGE_KEY = 'user_menu';
const NONE: Permission = { view: false, create: false, edit: false, delete: false, export: false };

/**
 * Single source of the logged-in user's screen permissions.
 * Loaded once from /api/user-menu/ (role based) and cached for the session.
 * The backend enforces the same rules; this only drives the UI.
 */
@Injectable({ providedIn: 'root' })
export class PermissionService {
  private menuSubject = new BehaviorSubject<MenuItem[] | null>(this.readCache());
  readonly menu$ = this.menuSubject.asObservable();
  private inFlight$: Observable<MenuItem[]> | null = null;
  private hiddenMenus$: Observable<string[]> | null = null;

  constructor(private menuService: MenuService) {}

  /** Loads permissions if not loaded yet. */
  load(force = false): Observable<MenuItem[]> {
    const cached = this.menuSubject.value;
    if (cached && !force) return of(cached);
    if (!this.inFlight$) {
      this.inFlight$ = this.menuService.getUserMenu().pipe(
        tap(menu => {
          this.menuSubject.next(menu);
          try { sessionStorage.setItem(STORAGE_KEY, JSON.stringify(menu)); } catch { }
          this.inFlight$ = null;
        }),
        catchError(() => {
          this.inFlight$ = null;
          return of([] as MenuItem[]);
        }),
        shareReplay(1),
      );
    }
    return this.inFlight$;
  }

  /**
   * Top menus hidden from this user (keys of USER_ROLE_HIDDEN_MENUS): all of them for the "user" role, but Workflow
   * stays for one who leads a team; none for any other role, also when it was given the My Work page.
   */
  hiddenMenus(): Observable<string[]> {
    return this.load().pipe(switchMap(() => {
      if (!this.can('my-work', 'view')) return of([] as string[]);   // not the "user" role: no need to ask
      const all = Object.keys(USER_ROLE_HIDDEN_MENUS);
      this.hiddenMenus$ ??= this.menuService.getMyRole().pipe(
        map(me => (me.role ?? '').trim().toLowerCase() !== 'user' ? []
          : me.is_team_leader ? all.filter(m => m !== 'Workflow') : all),
        catchError(() => { this.hiddenMenus$ = null; return of(all); }),
        shareReplay(1),
      );
      return this.hiddenMenus$;
    }));
  }

  get menu(): MenuItem[] {
    return this.menuSubject.value ?? [];
  }

  permsFor(route: string): Permission {
    return this.menu.find(m => m.url === route)?.permissions ?? NONE;
  }

  /** `actions` may be one action or several ("any of"). */
  can(route: string, actions: PermissionAction | PermissionAction[]): boolean {
    const perm = this.permsFor(route);
    return (Array.isArray(actions) ? actions : [actions]).some(a => !!perm[a]);
  }

  /** Observable variant, re-evaluated when permissions are (re)loaded. */
  can$(route: string, actions: PermissionAction | PermissionAction[]): Observable<boolean> {
    return this.menu$.pipe(map(() => this.can(route, actions)));
  }

  clear(): void {
    try { sessionStorage.removeItem(STORAGE_KEY); } catch { }
    this.inFlight$ = null;
    this.hiddenMenus$ = null;
    this.menuSubject.next(null);
  }

  /** First URL segment, e.g. "/item-master?x=1" -> "item-master". */
  static routeOf(url: string): string {
    return (url || '').split('?')[0].split('#')[0].split('/').filter(Boolean)[0] ?? '';
  }

  private readCache(): MenuItem[] | null {
    try {
      const raw = sessionStorage.getItem(STORAGE_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  }
}
