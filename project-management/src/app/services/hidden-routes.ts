/**
 * Screens of the old "Master" menu (renamed "Master Old"), in menu order. The menu is hidden in the app:
 * these screens show in no menu or header tab and are never the landing page. The pages, their routes and
 * their permissions are unchanged (the current "Master" menu's screens are built on them).
 */
export const MASTER_OLD_ROUTES = [
  'uoms', 'attributes', 'manufacturer-details', 'discipline', 'value-master',
  'manufacturer-reference', 'noun-master', 'modifier-master', 'classification-value',
  'classification-master', 'material-group', 'item-source', 'data-source',
];

/**
 * Routes hidden from the menu only (matched by route, so renaming a page in the database does not bring it
 * back); the backend menu and the pages themselves are unchanged.
 * attributevalues = Attribute Values Units, item-category = Item Category, manufacturer-profile = Manufacturer
 * Profile, template-master = Template Master, long-text-search = Long Text Search, plus the Master Old screens.
 */
export const HIDDEN_ROUTES = [
  'item-master',     // Material Enrichment Old, see REPLACED_ROUTES
  'attributevalues', 'manufacturer-profile', 'item-category', 'template-master', 'long-text-search',
  ...MASTER_OLD_ROUTES,
];

/**
 * Old pages and the page used instead: opening the old one (bookmark, typed address) shows the new one (pageGuard).
 * item-master = "Material Enrichment Old", item-master-2 = "Material Enrichment" (was "Material Enrichment Update", the name
 * still used in code comments and in Project 1101). The old page, its permissions and its data are kept: to show it
 * again, remove it here and from HIDDEN_ROUTES.
 */
export const REPLACED_ROUTES: Record<string, string> = { 'item-master': 'item-master-2' };

/**
 * Top menus not shown to the "user" role, with their screens, which that role cannot open by URL either (pageGuard
 * sends them to My Work). Who it applies to: PermissionService.hiddenMenus().
 * item-master-2 (Material Enrichment) is not listed on purpose: the My Work cards open it as the editor
 * (New Material Request, continue a draft, correct a returned item).
 */
export const USER_ROLE_HIDDEN_MENUS: Record<string, string[]> = {
  'Project': ['project-configuration', 'user-management', 'role-permissions', 'login-history'],
  'Material Enrichment': ['item-master'],
  'Workflow': ['workflow', 'my-requests', 'tl-dashboard', 'pm-dashboard', 'class-assignment', 'team-management', 'workflow-history', 'user-history'],
};

/** True when the route (first URL segment) is hidden from the menu. */
export function isHiddenRoute(route: string | null | undefined): boolean {
  return HIDDEN_ROUTES.includes((route || '').trim().toLowerCase());
}
