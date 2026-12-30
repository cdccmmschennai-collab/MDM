import { inject } from '@angular/core';
import { ActivatedRouteSnapshot, CanActivateChildFn, Router } from '@angular/router';
import { map, switchMap } from 'rxjs/operators';
import { AuthService } from './auth.service';
import { PermissionService } from './permission.service';
import { REPLACED_ROUTES, USER_ROLE_HIDDEN_MENUS, isHiddenRoute } from './hidden-routes';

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
        // Landing page of everybody else: the Home page with the screens they may open; when all of them are hidden from
        // the menu (e.g. the Master Old ones) their first allowed screen
        if (menu.some(m => !isHiddenRoute(m.url))) return router.createUrlTree(['/home']);
        return menu.length ? router.createUrlTree(['/', menu[0].url]) : router.createUrlTree(['/unauthorized']);
      }
      // Project, Material Enrichment and Workflow are not for the "user" role
      if (hidden.some(m => USER_ROLE_HIDDEN_MENUS[m].includes(route))) {
        return router.createUrlTree(['/my-work']);
      }
      // an old page that is hidden from everybody: the page used instead (Project 1101 has neither of them)
      if (!autoProject && REPLACED_ROUTES[route]) return router.createUrlTree(['/', REPLACED_ROUTES[route]]);
      // the user's own account pages (profile menu): every logged-in user
      if (childRoute.data?.['ownAccount']) return true;
      // Home page (only the screens the user may open are on it): My Work for the users who have it
      if (childRoute.data?.['home']) return permissions.can('my-work', 'view') ? router.createUrlTree(['/my-work']) : true;
      // a hub page without a page of its own (Workflow home): allowed when any of its screens may be viewed
      const viewIfAny: string[] | undefined = childRoute.data?.['viewIfAny'];
      if (viewIfAny) {
        if (autoProject && route !== 'workflow') return router.createUrlTree(['/unauthorized']);   // Project 1100 screens
        return viewIfAny.some(r => permissions.can(r, 'view')) ? true : router.createUrlTree(['/unauthorized']);
      }
      return permissions.can(route, 'view') ? true : router.createUrlTree(['/unauthorized']);
    }),
  );
};
