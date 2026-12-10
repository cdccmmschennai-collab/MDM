import { ComponentRef, Injectable } from '@angular/core';
import {
  ActivatedRouteSnapshot,
  BaseRouteReuseStrategy,
  DetachedRouteHandle,
} from '@angular/router';

/**
 * Keeps screens alive while the user moves between them.
 *
 * Default Angular behaviour destroys a page component on navigation, so half-filled forms,
 * open dialogs, table filters/paging and search results are lost. This strategy detaches
 * the page instead and re-attaches the same instance when the user comes back, so the
 * screen is exactly as they left it. Nothing re-runs (no ngOnInit, no reload).
 *
 * Scope (opt-in, so nothing outside the app shell changes):
 *  - Only direct children of a route marked `data: { keepAliveChildren: true }` are kept
 *    (the authenticated Layout in app.routes.ts). Login / Unauthorized are never kept.
 *  - A single screen can opt out with `data: { keepAlive: false }` on its route.
 *
 * Route guards still run on every navigation, because the router evaluates guards before it
 * asks this strategy for a stored page, so permission checks (pageGuard) are unaffected.
 *
 * Cache lifetime: everything is destroyed by `clear()`, which Layout calls when it is
 * destroyed (logout, session expiry, redirect to /unauthorized). This makes sure one user's
 * data is never shown to the next user in the same tab.
 */
@Injectable({ providedIn: 'root' })
export class KeepAliveRouteStrategy extends BaseRouteReuseStrategy {
  private readonly stored = new Map<string, DetachedRouteHandle>();

  override shouldDetach(route: ActivatedRouteSnapshot): boolean {
    return this.isKeepAlive(route);
  }

  override store(route: ActivatedRouteSnapshot, handle: DetachedRouteHandle | null): void {
    const key = this.keyOf(route);
    if (handle) {
      this.stored.set(key, handle);
    } else {
      // The router calls store(route, null) right AFTER retrieve() while it re-attaches the
      // page, to tell us to forget the handle. The component is about to be shown again, so it
      // must NOT be destroyed here (doing so re-attached a dead component = blank page).
      this.stored.delete(key);
    }
  }

  override shouldAttach(route: ActivatedRouteSnapshot): boolean {
    return this.isKeepAlive(route) && this.stored.has(this.keyOf(route));
  }

  override retrieve(route: ActivatedRouteSnapshot): DetachedRouteHandle | null {
    if (!this.isKeepAlive(route)) return null;
    return this.stored.get(this.keyOf(route)) ?? null;
  }

  /**
   * Default: reuse when the route config is the same. A kept screen opened more than once
   * (item-master-2/<tab>: one header tab per material) has the same config for every copy, so it
   * is reused only for the same URL path; another path detaches this copy and attaches / creates its own.
   */
  override shouldReuseRoute(future: ActivatedRouteSnapshot, curr: ActivatedRouteSnapshot): boolean {
    if (future.routeConfig !== curr.routeConfig) return false;
    if (this.isKeepAlive(future) && this.keyOf(future) !== this.keyOf(curr)) return false;
    return true;
  }

  /** Destroys one kept page (its header tab was closed), so opening it again starts fresh. */
  forget(path: string): void {
    const key = (path || '').replace(/^\/+|\/+$/g, '');
    this.destroyHandle(this.stored.get(key));
    this.stored.delete(key);
  }

  /** Destroys every kept page. Call when the session ends. */
  clear(): void {
    this.stored.forEach(handle => this.destroyHandle(handle));
    this.stored.clear();
  }

  private isKeepAlive(route: ActivatedRouteSnapshot): boolean {
    const config = route.routeConfig;
    if (!config?.component) return false;                       // redirects / empty landing route
    if (config.data?.['keepAlive'] === false) return false;     // per-screen opt-out
    return route.parent?.routeConfig?.data?.['keepAliveChildren'] === true;
  }

  /** Full URL path (including route params) so /x/1 and /x/2 would be kept separately. */
  private keyOf(route: ActivatedRouteSnapshot): string {
    return route.pathFromRoot
      .map(r => r.url.map(segment => segment.toString()).join('/'))
      .filter(Boolean)
      .join('/');
  }

  /** DetachedRouteHandle is opaque in the public API; the router stores { componentRef, ... }. */
  private destroyHandle(handle: DetachedRouteHandle | undefined): void {
    const componentRef = (handle as { componentRef?: ComponentRef<unknown> } | undefined)?.componentRef;
    componentRef?.destroy();
  }
}
