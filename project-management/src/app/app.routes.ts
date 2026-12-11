import { NgModule } from '@angular/core';
import { RouterModule, Routes } from '@angular/router';
import { Login } from './pages/login/login';
import { StudentComponent } from './pages/student/student';
import { HTTP_INTERCEPTORS, HttpClientModule } from '@angular/common/http';
import { AuthInterceptor } from './interceptor/auth.interceptor';
import { BookList } from './pages/book-list/book-list';
import { Layout } from './pages/layout/layout';
import { Uom } from './pages/uom/uom';
import { UomMaster1 } from './pages/uom-master-1/uom-master-1';
import { Attributes } from './pages/attributes/attributes'
import { AttributeValues } from './pages/attribute-values/attribute-values';
import { AuthGuard } from './services/auth-guard';
import { pageGuard } from './services/page-guard';
import { UserManagement } from './pages/user-management/user-management';
import { RolePermissions } from './pages/role-permissions/role-permissions';
import { LoginHistory } from './pages/login-history/login-history';
import { ManufacturerDetails } from './pages/manufacturer-details/manufacturer-details';
import { ManufacturerProfile } from './pages/manufacturer-profile/manufacturer-profile';
import { Discipline } from './pages/discipline/discipline';
import { Itemcategory } from './pages/itemcategory/itemcategory';
import { Unauthorized } from './pages/unauthorized/unauthorized';
import { ValueMaster } from './pages/value-master/value-master';
import { ManufacturerReference } from './pages/manufacturer-reference/manufacturer-reference';
import { ProjectConfig } from './pages/project-config/project-config';
import { Noun } from './pages/noun/noun';
import { Modifer } from './pages/modifer/modifer';
import { TemplateMaster } from './pages/template-master/template-master';
import { ClassificationValue } from './pages/classification-value/classification-value';
import { ClassificationMaster } from './pages/classification-master/classification-master';
import { MaterialGroup } from './pages/material-group/material-group';
import { ItemSource } from './pages/item-source/item-source';
import { ItemMaster } from './pages/item-master/item-master';
import { ItemMaster2 } from './pages/item-master-2/item-master-2';
import { DataSource } from './pages/data-source/data-source';
import { AdvancedSearch } from './pages/advanced-search/advanced-search';
import { ItemAdvancedSearch } from './pages/item-advanced-search/item-advanced-search';
import { LongTextSearch } from './pages/long-text-search/long-text-search';
import { Report } from './pages/report/report';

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
      // { path: '', redirectTo: 'student', pathMatch: 'full' },
      { path: 'students', component: StudentComponent },
      { path: 'books', component: BookList },
      { path: 'uoms', component: Uom },
      { path: 'uom-master-1', component: UomMaster1 },
      { path: 'attributes', component: Attributes },
      { path: 'attributevalues', component: AttributeValues },
      { path: 'manufacturer-details', component: ManufacturerDetails },
      { path: 'manufacturer-profile', component: ManufacturerProfile },
      { path: 'discipline', component: Discipline },
      { path: 'item-category', component: Itemcategory },
      { path: 'value-master', component: ValueMaster },
      { path: 'manufacturer-reference', component: ManufacturerReference },
      { path: 'project-configuration', component: ProjectConfig },
      { path: 'noun-master', component: Noun },
      { path: 'modifier-master', component: Modifer },
      { path: 'template-master', component: TemplateMaster },
      { path: 'classification-value', component: ClassificationValue },
      { path: 'classification-master', component: ClassificationMaster },
      { path: 'material-group', component: MaterialGroup },
      { path: 'item-source', component: ItemSource },
      { path: 'item-master', component: ItemMaster },
      // Item Master 1 was removed: old links / bookmarks open Material Enrichment
      { path: 'item-master-1', redirectTo: 'item-master', pathMatch: 'full' },
      { path: 'item-master-2', component: ItemMaster2 },
      // another material opened from Material Enrichment Update: its own header tab and its own kept screen
      { path: 'item-master-2/:tab', component: ItemMaster2 },
      { path: 'data-source', component: DataSource },
      { path: 'advanced-search', component: AdvancedSearch },
      { path: 'item-search', component: ItemAdvancedSearch },
      { path: 'long-text-search', component: LongTextSearch },
      { path: 'report', component: Report },
      { path: 'user-management', component: UserManagement },
      { path: 'role-permissions', component: RolePermissions },
      { path: 'login-history', component: LoginHistory },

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
