import { MenuItem } from './menu.service';
import { WORKFLOW_SECTIONS } from './workflow-sections';
import { MASTER_OLD_ROUTES, isHiddenRoute } from './hidden-routes';

export interface MenuGroup {
  label: string;
  icon: string;
  items: MenuItem[];
  /** one-page section (Report, Material Enrichment): its button in the top bar opens the page itself */
  direct?: boolean;
  /** a page of its own that also shows the section's screens (Workflow) */
  home?: string;
}

/** The Home page: My Work for the users who have it, else pages/home-page. Both show all sections (shared/menu-sections). */
export const HOME_PATH = 'home';
export const MY_WORK_PATH = 'my-work';
export const MY_WORK = 'My Work';

/** Order of the sections on the Home page; sections not listed come after these. */
export const HOME_ORDER = [MY_WORK, 'Master', 'Search', 'Workflow', 'Project'];

type MenuGroupConfig = Omit<MenuGroup, 'items'> & { routes: string[] };

/**
 * The menu sections and the routes under each one, in display order (top bar and Home page).
 * Item labels come from the backend menu (/api/user-menu/), so only pages the user is
 * permitted to view appear, and a section with no permitted pages is hidden.
 */
const MENU_GROUPS: MenuGroupConfig[] = [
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
  // one page: item-master (Material Enrichment Old) is in HIDDEN_ROUTES
  { label: 'Material Enrichment', icon: 'pi pi-box', routes: ['item-master', 'item-master-2'], direct: true },
  // Employee -> Team Leader approval: shown only with at least one permitted screen (team members, TLs, admins).
  // The Workflow home page (pages/workflow-home) shows the same screens in sections.
  { label: 'Workflow', icon: 'pi pi-check-square', routes: ['my-requests', 'tl-dashboard', 'pm-dashboard', 'class-assignment', 'team-management', 'workflow-history', 'user-history'], home: 'workflow' },
  // section of its own (was under Project): opens the Report page directly
  { label: 'Report', icon: 'pi pi-chart-bar', routes: ['report'], direct: true },
];

/** The sections of Project 1101 (MM Auto Generate). */
const AUTO_PROJECT_MENU_GROUPS: MenuGroupConfig[] = [
  { label: 'My Work', icon: 'pi pi-home', routes: ['enrichment-queue', 'item-master-2', 'my-drafts', 'all-drafts', 'submitted-items', 'all-materials', 'returned-items', 'my-status', 'daily-production'] },
  { label: 'Master', icon: 'pi pi-database', routes: ['uom-master-1', 'attribute-master-1', 'discipline-1', 'value-master-1', 'noun-master-1', 'modifier-master-1', 'material-group-1', 'data-source-1', 'manufacturer-details-1', 'manufacturer-reference-1', 'class-master'] },
  { label: 'Search', icon: 'pi pi-search', routes: ['advanced-search', 'item-search'] },
  // the workflow screens of Project 1100 by the user's role, here with this project's materials
  { label: 'Workflow', icon: 'pi pi-check-square', routes: ['my-requests', 'tl-dashboard', 'pm-dashboard', 'team-management', 'workflow-history', 'user-history'], home: 'workflow' },
];

/** Icon and one line of explanation of each screen's tile. A screen missing here still shows, with a plain icon. */
export const MENU_TILES: Record<string, { icon: string; subtitle: string }> = {
  'uom-master-1': { icon: 'pi pi-calculator', subtitle: 'Units of measure' },
  'attribute-master-1': { icon: 'pi pi-tags', subtitle: 'Attributes used to describe materials' },
  'discipline-1': { icon: 'pi pi-sitemap', subtitle: 'Engineering disciplines' },
  'value-master-1': { icon: 'pi pi-list', subtitle: 'Attribute values and their abbreviations' },
  'noun-master-1': { icon: 'pi pi-book', subtitle: 'Nouns of the material classes' },
  'modifier-master-1': { icon: 'pi pi-sliders-h', subtitle: 'Modifiers of the material classes' },
  'material-group-1': { icon: 'pi pi-objects-column', subtitle: 'Material group IDs and descriptions' },
  'item-source-1': { icon: 'pi pi-file-import', subtitle: 'Materials as received from the client' },
  'data-source-1': { icon: 'pi pi-server', subtitle: 'Sources of the material data' },
  'manufacturer-details-1': { icon: 'pi pi-building', subtitle: 'Manufacturers and their codes' },
  'manufacturer-reference-1': { icon: 'pi pi-link', subtitle: 'Manufacturer part numbers of the materials' },
  'classification-value-1': { icon: 'pi pi-table', subtitle: 'Attribute values of each material' },
  'classification-master-1': { icon: 'pi pi-th-large', subtitle: 'Classes with their attributes' },
  'class-master': { icon: 'pi pi-th-large', subtitle: 'Material classes of this project' },
  'advanced-search': { icon: 'pi pi-search', subtitle: 'By manufacturer, part number or long text' },
  'item-search': { icon: 'pi pi-filter', subtitle: 'By class and attribute values' },
  'project-configuration': { icon: 'pi pi-cog', subtitle: 'Projects and their settings' },
  'user-management': { icon: 'pi pi-users', subtitle: 'User accounts and roles' },
  'role-permissions': { icon: 'pi pi-shield', subtitle: 'What each role may see and do' },
  'login-history': { icon: 'pi pi-history', subtitle: 'Logins and logouts of the users' },
  'item-master': { icon: 'pi pi-box', subtitle: 'Enrich materials class by class' },
  'item-master-2': { icon: 'pi pi-pen-to-square', subtitle: 'Classify a material and fill in its attributes' },
  'report': { icon: 'pi pi-chart-bar', subtitle: 'Incomplete fields and attributes, with export' },
  // as on the Workflow home page
  ...Object.fromEntries(WORKFLOW_SECTIONS.flatMap(s => s.cards).map(c => [c.route, { icon: c.icon, subtitle: c.subtitle }])),
  // the wording and icons of the My Work tiles (pages/project-my-work)
  'enrichment-queue': { icon: 'pi pi-plus-circle', subtitle: 'Enter a material, generate its code and submit it' },
  'my-drafts': { icon: 'pi pi-file-edit', subtitle: 'Continue the materials you saved as draft' },
  'all-drafts': { icon: 'pi pi-folder-open', subtitle: 'Drafts of every user, still to be finished' },
  'submitted-items': { icon: 'pi pi-send', subtitle: 'Your submitted materials and their current status' },
  'all-materials': { icon: 'pi pi-box', subtitle: 'View all materials and their current status' },
  'returned-items': { icon: 'pi pi-history', subtitle: 'Items returned to you, with the reason' },
  'my-status': { icon: 'pi pi-chart-bar', subtitle: 'Overall summary of your work' },
  'daily-production': { icon: 'pi pi-gauge', subtitle: 'Your work per day against the daily target' },
};

/**
 * Menu items that can open ANOTHER copy of their page in a new header tab (route <page>/<id>, the ↗ on their tile), while
 * the page is open; the copy already open and its unsaved changes stay under their own tab.
 */
export const OPEN_COPY_ROUTES = ['item-master-2'];

/** Open header tabs of this browser tab (Layout), kept across a refresh and cleared when the session ends. */
export const TABS_STORAGE_KEY = 'app-page-tabs';

export function routeOfItem(item: MenuItem): string {
  return (item.url || '').trim().toLowerCase();
}

/**
 * Master menu screens (routes '<name>-1') are shown without the old " 1" ("UOM Master 1" -> "UOM Master"),
 * also while a server still has the old page names (before migration 0026_rename_master_menus). Display only:
 * routes and permissions are unchanged; other names are returned as they are.
 */
function displayItem(item: MenuItem): MenuItem {
  if (!routeOfItem(item).endsWith('-1') || !/ 1$/.test(item.name || '')) return item;
  return { ...item, name: item.name.replace(/ 1$/, '') };
}

/** The backend menu without the screens hidden from the menu (services/hidden-routes.ts; the pages are unchanged). */
export function visibleItems(menu: MenuItem[]): MenuItem[] {
  return menu.filter(m => !isHiddenRoute(m.url)).map(displayItem);
}

/** hiddenMenus: PermissionService.hiddenMenus() (the "user" role). autoProject: Project 1101. */
export function buildMenuGroups(items: MenuItem[], hiddenMenus: string[], autoProject: boolean): MenuGroup[] {
  const byRoute = new Map(items.map(m => [routeOfItem(m), m]));
  return (autoProject ? AUTO_PROJECT_MENU_GROUPS : MENU_GROUPS)
    .filter(g => !hiddenMenus.includes(g.label))
    .map(({ routes, ...g }) => ({ ...g, items: routes.map(r => byRoute.get(r)).filter((m): m is MenuItem => !!m) }))
    .filter(g => g.items.length > 0);
}
