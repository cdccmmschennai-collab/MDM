import { NgModule, inject } from '@angular/core';
import { RedirectCommand, Router, RouterModule, Routes } from '@angular/router';
import { Login } from './pages/login/login';
import { StudentComponent } from './pages/student/student';
import { HTTP_INTERCEPTORS, HttpClientModule } from '@angular/common/http';
import { AuthInterceptor } from './interceptor/auth.interceptor';
import { BookList } from './pages/book-list/book-list';
import { Layout } from './pages/layout/layout';
import { Uom } from './pages/uom/uom';
import { UomMaster1 } from './pages/uom-master-1/uom-master-1';
import { Attributes } from './pages/attributes/attributes'
import { AttributeMaster1 } from './pages/attribute-master-1/attribute-master-1';
import { AttributeValues } from './pages/attribute-values/attribute-values';
import { AuthGuard } from './services/auth-guard';
import { AuthService } from './services/auth.service';
import { pageGuard } from './services/page-guard';
import { UserManagement } from './pages/user-management/user-management';
import { RolePermissions } from './pages/role-permissions/role-permissions';
import { LoginHistory } from './pages/login-history/login-history';
import { ManufacturerDetails } from './pages/manufacturer-details/manufacturer-details';
import { ManufacturerProfile } from './pages/manufacturer-profile/manufacturer-profile';
import { Discipline } from './pages/discipline/discipline';
import { Discipline1 } from './pages/discipline-1/discipline-1';
import { Itemcategory } from './pages/itemcategory/itemcategory';
import { Unauthorized } from './pages/unauthorized/unauthorized';
import { ValueMaster } from './pages/value-master/value-master';
import { ValueMaster1 } from './pages/value-master-1/value-master-1';
import { ManufacturerReference } from './pages/manufacturer-reference/manufacturer-reference';
import { ProjectConfig } from './pages/project-config/project-config';
import { Noun } from './pages/noun/noun';
import { NounMaster1 } from './pages/noun-master-1/noun-master-1';
import { Modifer } from './pages/modifer/modifer';
import { ModifierMaster1 } from './pages/modifier-master-1/modifier-master-1';
import { TemplateMaster } from './pages/template-master/template-master';
import { ClassificationValue } from './pages/classification-value/classification-value';
import { ClassificationMaster } from './pages/classification-master/classification-master';
import { MaterialGroup } from './pages/material-group/material-group';
import { MaterialGroup1 } from './pages/material-group-1/material-group-1';
import { ItemSource } from './pages/item-source/item-source';
import { ItemSource1 } from './pages/item-source-1/item-source-1';
import { ItemMaster } from './pages/item-master/item-master';
import { ItemMaster2 } from './pages/item-master-2/item-master-2';
import { DataSource } from './pages/data-source/data-source';
import { DataSource1 } from './pages/data-source-1/data-source-1';
import { ManufacturerDetails1 } from './pages/manufacturer-details-1/manufacturer-details-1';
import { ManufacturerReference1 } from './pages/manufacturer-reference-1/manufacturer-reference-1';
import { ClassificationValue1 } from './pages/classification-value-1/classification-value-1';
import { ClassificationMaster1 } from './pages/classification-master-1/classification-master-1';
import { AdvancedSearch } from './pages/advanced-search/advanced-search';
import { ItemAdvancedSearch } from './pages/item-advanced-search/item-advanced-search';
import { LongTextSearch } from './pages/long-text-search/long-text-search';
import { Report } from './pages/report/report';
import { MyRequests } from './pages/my-requests/my-requests';
import { TlDashboard } from './pages/tl-dashboard/tl-dashboard';
import { ClassAssignment } from './pages/class-assignment/class-assignment';
import { TeamManagement } from './pages/team-management/team-management';
import { WorkflowHistory } from './pages/workflow-history/workflow-history';
import { UserHistory } from './pages/user-history/user-history';
import { WorkflowHome } from './pages/workflow-home/workflow-home';
import { MyWork } from './pages/my-work/my-work';
import { NewMaterialRequest } from './pages/new-material-request/new-material-request';
import { AllMaterials } from './pages/all-materials/all-materials';
import { MyDrafts } from './pages/my-drafts/my-drafts';
import { SubmittedItems } from './pages/submitted-items/submitted-items';
import { MyProfile } from './pages/my-profile/my-profile';
import { ChangePassword } from './pages/change-password/change-password';
import { EditDetails } from './pages/edit-details/edit-details';
import { AccountSettings } from './pages/account-settings/account-settings';
import { MyLoginHistory } from './pages/my-login-history/my-login-history';
import { MyStatus } from './pages/my-status/my-status';
import { DailyProductionPage } from './pages/daily-production/daily-production';
import { WorkAnalysisPage } from './pages/work-analysis/work-analysis';
import { AuditTrail } from './pages/audit-trail/audit-trail';
import { HomePage } from './pages/home-page/home-page';
import { ProjectMyWork } from './pages/project-my-work/project-my-work';
import { ProjectMaterialList } from './pages/project-material-list/project-material-list';
import { ProjectMyStatus } from './pages/project-my-status/project-my-status';
import { ProjectDailyProduction } from './pages/project-daily-production/project-daily-production';
import { ProjectWorkAnalysis } from './pages/project-work-analysis/project-work-analysis';
import { ProjectMyRequests } from './pages/project-my-requests/project-my-requests';
import { ProjectMaterialEntry } from './pages/project-material-entry/project-material-entry';
import { ProjectManufacturerReference } from './pages/project-manufacturer-reference/project-manufacturer-reference';
import { ClassMasterPage } from './pages/class-master/class-master';

/** Route used only while Project 1101 (MM Auto Generate) is open; otherwise the router goes on to the next match. */
const inAutoProject = [() => inject(AuthService).isAutoProject()];
/** Material Code Generation of Project 1101: Material Enrichment Update, ready for a new material. */
const toNewMaterial = () => new RedirectCommand(inject(Router).createUrlTree(['/item-master-2']), { state: { show: 'new' } });

export const routes: Routes = [
  { path: 'login', component: Login },
  { path: 'unauthorized', component:Unauthorized },
  {
    path: '',
    component: Layout,
    canActivate: [AuthGuard],
    canActivateChild: [AuthGuard, pageGuard],
    // Keep each screen's state when navigating away and back (see KeepAliveRouteStrategy).
    data: { keepAliveChildren: true },
    children: [
      // Landing page: pageGuard redirects to the first screen the role can view
      { path: '', pathMatch: 'full', children: [] },
      // Home page: every menu section with its tiles. For every user: it shows only what the user may open
      { path: 'home', component: HomePage, data: { keepAlive: false, home: true } },
      // Project 1101: its own screens, before the Project 1100 ones of the same path
      { path: 'my-work', component: ProjectMyWork, canMatch: inAutoProject, data: { keepAlive: false } },
      { path: 'enrichment-queue', canMatch: inAutoProject, canActivate: [toNewMaterial], children: [] },
      { path: 'all-drafts', component: ProjectMaterialList, canMatch: inAutoProject, data: { keepAlive: false, list: 'queue' } },
      { path: 'my-drafts', component: ProjectMaterialList, canMatch: inAutoProject, data: { keepAlive: false, list: 'drafts' } },
      { path: 'submitted-items', component: ProjectMaterialList, canMatch: inAutoProject, data: { keepAlive: false, list: 'submitted' } },
      { path: 'returned-items', component: ProjectMaterialList, canMatch: inAutoProject, data: { keepAlive: false, list: 'returned' } },
      { path: 'all-materials', component: ProjectMaterialList, canMatch: inAutoProject, data: { keepAlive: false, list: 'all' } },
      { path: 'my-status', component: ProjectMyStatus, canMatch: inAutoProject, data: { keepAlive: false } },
      { path: 'daily-production', component: ProjectDailyProduction, canMatch: inAutoProject, data: { keepAlive: false } },
      { path: 'missing-attributes', component: ProjectWorkAnalysis, canMatch: inAutoProject, data: { keepAlive: false, category: 'missing-attributes' } },
      { path: 'unchanged-submissions', component: ProjectWorkAnalysis, canMatch: inAutoProject, data: { keepAlive: false, category: 'unchanged-submissions' } },
      { path: 'basic-text-enrichment', component: ProjectWorkAnalysis, canMatch: inAutoProject, data: { keepAlive: false, category: 'basic-text' } },
      { path: 'mandatory-pending', component: ProjectWorkAnalysis, canMatch: inAutoProject, data: { keepAlive: false, category: 'mandatory-pending' } },
      { path: 'my-requests', component: ProjectMyRequests, canMatch: inAutoProject, data: { keepAlive: false } },
      { path: 'item-master-2', component: ProjectMaterialEntry, canMatch: inAutoProject },
      { path: 'item-master-2/:tab', component: ProjectMaterialEntry, canMatch: inAutoProject },
      { path: 'manufacturer-reference-1', component: ProjectManufacturerReference, canMatch: inAutoProject, data: { keepAlive: false } },
      { path: 'class-master', component: ClassMasterPage, canMatch: inAutoProject },
      // { path: '', redirectTo: 'student', pathMatch: 'full' },
      { path: 'students', component: StudentComponent },
      { path: 'books', component: BookList },
      { path: 'uoms', component: Uom },
      { path: 'uom-master-1', component: UomMaster1 },
      { path: 'attributes', component: Attributes },
      { path: 'attribute-master-1', component: AttributeMaster1 },
      { path: 'attributevalues', component: AttributeValues },
      { path: 'manufacturer-details', component: ManufacturerDetails },
      { path: 'manufacturer-profile', component: ManufacturerProfile },
      { path: 'discipline', component: Discipline },
      { path: 'discipline-1', component: Discipline1 },
      { path: 'item-category', component: Itemcategory },
      { path: 'value-master', component: ValueMaster },
      { path: 'value-master-1', component: ValueMaster1 },
      { path: 'manufacturer-reference', component: ManufacturerReference },
      { path: 'project-configuration', component: ProjectConfig },
      { path: 'noun-master', component: Noun },
      { path: 'noun-master-1', component: NounMaster1 },
      { path: 'modifier-master', component: Modifer },
      { path: 'modifier-master-1', component: ModifierMaster1 },
      { path: 'template-master', component: TemplateMaster },
      { path: 'classification-value', component: ClassificationValue },
      { path: 'classification-master', component: ClassificationMaster },
      { path: 'material-group', component: MaterialGroup },
      { path: 'material-group-1', component: MaterialGroup1 },
      { path: 'item-source', component: ItemSource },
      { path: 'item-source-1', component: ItemSource1 },
      { path: 'item-master', component: ItemMaster },
      // Item Master 1 was removed: old links / bookmarks open Material Enrichment
      { path: 'item-master-1', redirectTo: 'item-master', pathMatch: 'full' },
      { path: 'item-master-2', component: ItemMaster2 },
      // another material opened from Material Enrichment Update: its own header tab and its own kept screen
      { path: 'item-master-2/:tab', component: ItemMaster2 },
      { path: 'data-source', component: DataSource },
      { path: 'data-source-1', component: DataSource1 },
      { path: 'manufacturer-details-1', component: ManufacturerDetails1 },
      { path: 'manufacturer-reference-1', component: ManufacturerReference1 },
      { path: 'classification-value-1', component: ClassificationValue1 },
      { path: 'classification-master-1', component: ClassificationMaster1 },
      { path: 'advanced-search', component: AdvancedSearch },
      { path: 'item-search', component: ItemAdvancedSearch },
      { path: 'long-text-search', component: LongTextSearch },
      { path: 'report', component: Report },
      { path: 'user-management', component: UserManagement },
      { path: 'role-permissions', component: RolePermissions },
      { path: 'login-history', component: LoginHistory },
      // Employee -> Team Leader approval of material changes (backend: ex3/workflow)
      { path: 'my-requests', component: MyRequests },
      { path: 'tl-dashboard', component: TlDashboard },
      { path: 'pm-dashboard', component: TlDashboard, data: { stage: 'pm' } },
      { path: 'class-assignment', component: ClassAssignment },
      { path: 'team-management', component: TeamManagement },
      { path: 'workflow-history', component: WorkflowHistory },
      { path: 'user-history', component: UserHistory },
      // My Work: landing dashboard of the "user" role (see pageGuard) and the screens behind its cards.
      // The user's own lists and counts are not kept alive: they are read again on every visit, so a save, submit
      // or resubmit in the editor shows at once. My Drafts, Submitted Items and My Status open for whoever has My Work.
      { path: 'my-work', component: MyWork, data: { keepAlive: false } },
      { path: 'new-material-request', component: NewMaterialRequest },
      { path: 'all-materials', component: AllMaterials },
      { path: 'my-drafts', component: MyDrafts, data: { keepAlive: false, viewIfAny: ['my-work'] } },
      { path: 'submitted-items', component: SubmittedItems, data: { keepAlive: false, viewIfAny: ['my-work'] } },
      { path: 'my-status', component: MyStatus, data: { keepAlive: false, viewIfAny: ['my-work'] } },
      { path: 'daily-production', component: DailyProductionPage, data: { keepAlive: false, viewIfAny: ['my-work'] } },
      // four separate containers of My Work, one page component; category = the API's (ex3/workflow/work_analysis.py)
      { path: 'missing-attributes', component: WorkAnalysisPage, data: { keepAlive: false, viewIfAny: ['my-work'], category: 'missing-attributes' } },
      { path: 'unchanged-submissions', component: WorkAnalysisPage, data: { keepAlive: false, viewIfAny: ['my-work'], category: 'unchanged-submissions' } },
      { path: 'basic-text-enrichment', component: WorkAnalysisPage, data: { keepAlive: false, viewIfAny: ['my-work'], category: 'basic-text' } },
      { path: 'mandatory-pending', component: WorkAnalysisPage, data: { keepAlive: false, viewIfAny: ['my-work'], category: 'mandatory-pending' } },
      // profile menu (top right): the user's own account, for every role
      { path: 'my-profile', component: MyProfile, data: { keepAlive: false, ownAccount: true } },
      { path: 'account-settings', component: AccountSettings, data: { keepAlive: false, ownAccount: true } },
      { path: 'edit-details', component: EditDetails, data: { keepAlive: false, ownAccount: true } },
      { path: 'change-password', component: ChangePassword, data: { keepAlive: false, ownAccount: true } },
      { path: 'my-login-history', component: MyLoginHistory, data: { keepAlive: false, ownAccount: true } },
      { path: 'audit-trail', component: AuditTrail, data: { keepAlive: false } },
      // Workflow home (the Workflow header in the top menu): the screens above as cards. It has no page / permission
      // of its own: it opens for anyone who can view at least one of these screens (see pageGuard).
      {
        path: 'workflow', component: WorkflowHome,
        data: { viewIfAny: ['my-requests', 'tl-dashboard', 'pm-dashboard', 'class-assignment', 'team-management', 'workflow-history', 'user-history'] },
      },

    ]
  },
  { path: '**', redirectTo: 'login' }
  
];

@NgModule({
  imports: [RouterModule.forRoot(routes)],
  exports: [RouterModule],
  providers: [
    { provide: HTTP_INTERCEPTORS, useClass: AuthInterceptor, multi: true },
  ]

})
export class AppRoutingModule { }
