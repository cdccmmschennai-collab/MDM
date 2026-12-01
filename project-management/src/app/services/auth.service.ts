import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { BehaviorSubject, Observable, tap } from 'rxjs';
import {environment } from '../../environments/environment'
import { Router } from '@angular/router';
import { PermissionService } from './permission.service';


const API_LOGIN = environment.apiUrl+'token/';
const API_REFRESH = environment.apiUrl+'token/refresh/';
export const API_LOGOUT = environment.apiUrl+'logout/';

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private accessTokenSubject = new BehaviorSubject<string | null>(sessionStorage.getItem('access_token'));
  public accessToken$ = this.accessTokenSubject.asObservable();

  constructor(private http: HttpClient, private router: Router, private permissions: PermissionService) {}

  /** Logged-in user's profile (GET /api/me/): username, names, role, last_login. */
  me(): Observable<any> {
    return this.http.get<any>(environment.apiUrl + 'me/');
  }

  login(username: string, password: string): Observable<any> {
    return this.http.post<any>(API_LOGIN, { username, password }).pipe(
      tap(tokens => {
        this.permissions.clear(); // new user -> reload role permissions
        sessionStorage.setItem('access_token', tokens.access);
        sessionStorage.setItem('refresh_token', tokens.refresh);
        this.accessTokenSubject.next(tokens.access);
       
      })
    );
  }

  refreshToken(): Observable<any> {
    const refresh = sessionStorage.getItem('refresh_token');
    return this.http.post<any>(API_REFRESH, { refresh }).pipe(
      tap(tokens => {
        sessionStorage.setItem('access_token', tokens.access);
        if (tokens.refresh) {
          sessionStorage.setItem('refresh_token', tokens.refresh);
        }
        this.accessTokenSubject.next(tokens.access);
      })
    );
  }

  getAccessToken(): string | null {
    return sessionStorage.getItem('access_token');
  }

  /**
   * Ends the session. The backend records the logout in Login History and revokes the
   * session's tokens; the call is fire-and-forget so logout never waits or fails.
   * reason: 'manual' (user clicked Logout) or 'expired' (token invalid / refresh failed).
   */
  logout(reason: 'manual' | 'expired' = 'manual'): void {
    const refresh = sessionStorage.getItem('refresh_token');
    if (refresh) {
      this.http.post(API_LOGOUT, { refresh, reason }).subscribe({ error: () => {} });
    }
    sessionStorage.removeItem('access_token');
    sessionStorage.removeItem('refresh_token');    
    this.accessTokenSubject.next(null);
    this.permissions.clear();
    sessionStorage.clear();
    this.router.navigate(['/login']);
  }

  isLoggedIn(): boolean {
    return !!sessionStorage.getItem('access_token');
  }
}
