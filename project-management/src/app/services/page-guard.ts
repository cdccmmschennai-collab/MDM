import { inject } from '@angular/core';
import { ActivatedRouteSnapshot, CanActivateChildFn, Router } from '@angular/router';
import { map } from 'rxjs/operators';
import { PermissionService } from './permission.service';

/**
 * Blocks opening a screen (also by typing its URL) unless the user's role has View on it.
 * The child route's path must equal core_page.route.
 */
export const pageGuard: CanActivateChildFn = (childRoute: ActivatedRouteSnapshot) => {
  const permissions = inject(PermissionService);
  const router = inject(Router);
  // first segment: 'item-master-2/:tab' (an extra header tab of the same screen) checks 'item-master-2'
  const route = (childRoute.routeConfig?.path ?? '').split('/')[0];

  return permissions.load().pipe(
    map(menu => {
      if (!route) {
        // Landing page: send the user to their first allowed screen
        return menu.length ? router.createUrlTree(['/', menu[0].url]) : router.createUrlTree(['/unauthorized']);
      }
      return permissions.can(route, 'view') ? true : router.createUrlTree(['/unauthorized']);
    }),
  );
};
