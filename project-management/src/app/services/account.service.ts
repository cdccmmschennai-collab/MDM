import { Injectable } from '@angular/core';
import { HttpClient, HttpErrorResponse, HttpParams } from '@angular/common/http';
import { NavigationEnd, Router, UrlTree } from '@angular/router';
import { Observable, Subject } from 'rxjs';
import { filter, tap } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import { LoginHistoryRow } from './admin.service';

export interface MyAccount {
  username: string;
  first_name: string;
  last_name: string;
  email: string;                     // company email, also used by Microsoft sign-in
  personal_email: string;
  phone: string;
  discipline: number | null;
  discipline_name: string | null;
  discipline_options: { id: number; discipline: string }[];
  // read-only: maintained by an admin
  role_name: string | null;
  employee_id: string | null;
  department: string;
  designation: string;
  office: string;
  join_date: string | null;          // YYYY-MM-DD
  reporting_manager: string | null;  // Team Leader of the user's team
  is_active: boolean;
  last_login: string | null;
}

export type MyAccountChanges =
  Partial<Pick<MyAccount, 'first_name' | 'last_name' | 'email' | 'personal_email' | 'phone' | 'discipline'>>
  & { current_password?: string; new_password?: string };

export function fullName(a: Pick<MyAccount, 'first_name' | 'last_name' | 'username'>): string {
  return [a.first_name, a.last_name].filter(Boolean).join(' ') || a.username;
}

/** "Asha Kumar" -> "AK" */
export function initials(name: string): string {
  const words = name.trim().split(/\s+/).filter(Boolean);
  const last = words.length > 1 ? words[words.length - 1].charAt(0) : '';
  return ((words[0]?.charAt(0) ?? '') + last).toUpperCase() || '?';
}

/** Messages by field of a refused save (400); null for any other failure. */
export function fieldErrors(err: HttpErrorResponse): Record<string, string> | null {
  if (err?.status !== 400 || !err.error || typeof err.error !== 'object') return null;
  return Object.fromEntries(Object.entries(err.error).map(([k, v]) => [k, Array.isArray(v) ? v.join(' ') : String(v)]));
}

/** Pages of the profile menu, and pages Back must not return to. */
const NOT_BACK = ['my-profile', 'account-settings', 'edit-details', 'change-password', 'my-login-history'];

/** The logged-in user's own account and logins (profile menu, every role). */
@Injectable({ providedIn: 'root' })
export class AccountService {
  private changedSubject = new Subject<void>();
  /** Account saved: the profile menu reloads the name. */
  readonly changed$ = this.changedSubject.asObservable();

  /** Back of My Profile and Account Settings: the last page outside the profile menu ('/' = the role's landing page). */
  back: UrlTree;

  constructor(private http: HttpClient, router: Router) {
    this.back = router.parseUrl('/');
    router.events.pipe(filter(e => e instanceof NavigationEnd)).subscribe(e => {
      const page = e.urlAfterRedirects.split(/[/?#]/)[1] ?? '';
      if (page === 'login' || page === 'unauthorized') this.back = router.parseUrl('/');
      else if (!NOT_BACK.includes(page)) this.back = router.parseUrl(e.urlAfterRedirects);
    });
  }

  get(): Observable<MyAccount> {
    return this.http.get<MyAccount>(environment.apiUrl + 'my-account/');
  }

  save(changes: MyAccountChanges): Observable<MyAccount> {
    return this.http.patch<MyAccount>(environment.apiUrl + 'my-account/', changes)
      .pipe(tap(() => this.changedSubject.next()));
  }

  /** Own successful logins, latest first. */
  loginHistory(page: number, pageSize: number): Observable<{ count: number; results: LoginHistoryRow[] }> {
    return this.http.get<{ count: number; results: LoginHistoryRow[] }>(environment.apiUrl + 'my-login-history/',
      { params: new HttpParams().set('page', page).set('page_size', pageSize) });
  }
}
