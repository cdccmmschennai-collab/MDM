import { Injectable } from '@angular/core';
import { HttpClient, HttpParams } from '@angular/common/http';
import { Observable } from 'rxjs';
import { environment } from '../../environments/environment';

export interface AppUser {
  id?: number;
  username: string;
  first_name?: string;
  last_name?: string;
  email?: string;
  role?: number | null;
  role_name?: string | null;
  team?: string;
  is_active?: boolean;
  is_superuser?: boolean;
  last_login?: string | null;
  date_joined?: string;
  password?: string;
}

export interface AppRole {
  id?: number;
  name: string;
  is_admin: boolean;
  user_count?: number;
}

export interface RolePermissionRow {
  page_id: number;
  page_name: string;
  page_route: string;
  can_view: boolean;
  can_create: boolean;
  can_edit: boolean;
  can_delete: boolean;
  can_export: boolean;
}

export interface LoginHistoryRow {
  id: number;
  user: number | null;
  username: string;
  role_name: string | null;
  status: 'success' | 'failed';
  login_at: string;
  logout_at: string | null;
  logout_reason: '' | 'manual' | 'expired';
  duration_seconds: number | null;
  session_state: 'active' | 'logged_out' | 'expired' | null;
  ip_address: string | null;
  user_agent: string;
}

export interface LoginHistoryFilter {
  user?: number | null;
  status?: string | null;
  from?: string | null;  // YYYY-MM-DD
  to?: string | null;    // YYYY-MM-DD
}

/** User Management + Role Permissions APIs (core app). Admin role only. */
@Injectable({ providedIn: 'root' })
export class AdminService {
  private base = environment.apiUrl;

  constructor(private http: HttpClient) {}

  // Users
  getUsers(roleId?: number): Observable<AppUser[]> {
    const params = roleId ? new HttpParams().set('role', roleId) : undefined;
    return this.http.get<AppUser[]>(`${this.base}users/`, { params });
  }
  createUser(user: AppUser): Observable<AppUser> {
    return this.http.post<AppUser>(`${this.base}users/`, user);
  }
  updateUser(id: number, changes: Partial<AppUser>): Observable<AppUser> {
    return this.http.patch<AppUser>(`${this.base}users/${id}/`, changes);
  }
  deactivateUser(id: number): Observable<void> {
    return this.http.delete<void>(`${this.base}users/${id}/`);
  }
  resetPassword(id: number, password: string): Observable<any> {
    return this.http.post(`${this.base}users/${id}/reset-password/`, { password });
  }

  // Login history (read-only)
  getLoginHistory(filter: LoginHistoryFilter = {}): Observable<LoginHistoryRow[]> {
    let params = new HttpParams();
    Object.entries(filter).forEach(([key, value]) => {
      if (value !== null && value !== undefined && value !== '') params = params.set(key, String(value));
    });
    return this.http.get<LoginHistoryRow[]>(`${this.base}login-history/`, { params });
  }

  // Roles
  getRoles(): Observable<AppRole[]> {
    return this.http.get<AppRole[]>(`${this.base}roles/`);
  }
  createRole(role: AppRole): Observable<AppRole> {
    return this.http.post<AppRole>(`${this.base}roles/`, role);
  }
  updateRole(id: number, role: Partial<AppRole>): Observable<AppRole> {
    return this.http.patch<AppRole>(`${this.base}roles/${id}/`, role);
  }
  deleteRole(id: number): Observable<void> {
    return this.http.delete<void>(`${this.base}roles/${id}/`);
  }
  getRolePermissions(id: number): Observable<RolePermissionRow[]> {
    return this.http.get<RolePermissionRow[]>(`${this.base}roles/${id}/permissions/`);
  }
  saveRolePermissions(id: number, rows: RolePermissionRow[]): Observable<RolePermissionRow[]> {
    return this.http.put<RolePermissionRow[]>(`${this.base}roles/${id}/permissions/`, rows);
  }
  getRoleUsers(id: number): Observable<AppUser[]> {
    return this.http.get<AppUser[]>(`${this.base}roles/${id}/users/`);
  }
  assignUsers(roleId: number, userIds: number[]): Observable<{ detail: string; updated: number }> {
    return this.http.post<{ detail: string; updated: number }>(`${this.base}roles/${roleId}/assign-users/`, { user_ids: userIds });
  }
}
