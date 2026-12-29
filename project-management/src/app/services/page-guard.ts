import { inject } from '@angular/core';
import { ActivatedRouteSnapshot, CanActivateChildFn, Router } from '@angular/router';
import { map, switchMap } from 'rxjs/operators';
import { AuthService } from './auth.service';
import { PermissionService } from './permission.service';
import { USER_ROLE_HIDDEN_MENUS, isHiddenRoute } from './hidden-routes';

/**
 * Blocks opening a screen (also by typing its URL) unless the user's role has View on it.
 * The child route's path must equal core_page.route.
 */
export const pageGuard: CanActivateChildFn = (childRoute: ActivatedRouteSnapshot) => {
  const permissions = inject(PermissionService);
  const router = inject(Router);
  const autoProject = inject(AuthService).isAutoProject();
  // first segment: 'item-master-2/:tab' (an extra header tab of the same screen) checks 'item-master-2'
  const route = (childRoute.routeConfig?.path ?? '').split('/')[0];

  return permissions.load().pipe(
    switchMap(menu => permissions.hiddenMenus().pipe(map(hidden => ({ menu, hidden })))),
    map(({ menu, hidden }) => {
      if (!route) {
        // a role with the My Work dashboard ("user") lands on it; every other role as below
        if (permissions.can('my-work', 'view')) return router.createUrlTree(['/my-work']);
        // Landing page: send the user to their first allowed screen shown in the menu
        // (hidden screens, e.g. the Master Old ones, are skipped; the first allowed one if all are hidden)
        const first = menu.find(m => !isHiddenRoute(m.url)) ?? menu[0];
        return first ? router.createUrlTree(['/', first.url]) : router.createUrlTree(['/unauthorized']);
      }
      // Project, Material Enrichment and Workflow are not for the "user" role
      if (hidden.some(m => USER_ROLE_HIDDEN_MENUS[m].includes(route))) {
        return router.createUrlTree(['/my-work']);
      }
      // the user's own account pages (profile menu): every logged-in user
      if (childRoute.data?.['ownAccount']) return true;
      // a hub page without a page of its own (Workflow home): allowed when any of its screens may be viewed
      const viewIfAny: string[] | undefined = childRoute.data?.['viewIfAny'];
      if (viewIfAny) {
        if (autoProject) return router.createUrlTree(['/unauthorized']);   // Project 1100 screens (workflow, drafts)
        return viewIfAny.some(r => permissions.can(r, 'view')) ? true : router.createUrlTree(['/unauthorized']);
      }
      return permissions.can(route, 'view') ? true : router.createUrlTree(['/unauthorized']);
    }),
  );
};
