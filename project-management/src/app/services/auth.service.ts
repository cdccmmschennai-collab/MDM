import { Injectable } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { BehaviorSubject, Observable, from, switchMap, tap } from 'rxjs';
import type { IPublicClientApplication } from '@azure/msal-browser';
import {environment } from '../../environments/environment'
import { Router } from '@angular/router';
import { PermissionService } from './permission.service';
import { ReportSession } from './report-session';


const API_LOGIN = environment.apiUrl+'token/';
const API_REFRESH = environment.apiUrl+'token/refresh/';
export const API_LOGOUT = environment.apiUrl+'logout/';
/** Sign in with Microsoft: GET = settings for the popup, POST {id_token} = our tokens (ex3/core/microsoft_auth.py) */
export const API_MS_LOGIN = environment.apiUrl+'auth/microsoft/';
const API_PROJECT_CODE = environment.apiUrl+'project-code/';
/** Project opened in this session; set once the server has accepted the code. */
const PROJECT_KEY = 'project_code';
/** MM Auto Generate: own screens and rights, see ex3/core/project_rules.py. */
const AUTO_PROJECT = '1101';
/** Page the Microsoft popup returns to; main.ts hands the answer back to the login page there. */
export const MS_REDIRECT_PATH = '/msal-redirect';

export interface MicrosoftLoginConfig { enabled: boolean; client_id: string; authority: string; }

@Injectable({
  providedIn: 'root'
})
export class AuthService {
  private accessTokenSubject = new BehaviorSubject<string | null>(sessionStorage.getItem('access_token'));
  public accessToken$ = this.accessTokenSubject.asObservable();

  constructor(private http: HttpClient, private router: Router, private permissions: PermissionService,
    private reportSession: ReportSession) {}

  /** Logged-in user's profile (GET /api/me/): username, names, role, last_login. */
  me(): Observable<any> {
    return this.http.get<any>(environment.apiUrl + 'me/');
  }

  login(username: string, password: string): Observable<any> {
    return this.http.post<any>(API_LOGIN, { username, password }).pipe(
      tap(tokens => this.storeTokens(tokens))
    );
  }

  /** Same session start for password and Microsoft sign-in. */
  private storeTokens(tokens: { access: string; refresh: string }): void {
    this.permissions.clear(); // new user -> reload role permissions
    this.reportSession.clear(); // new session -> Report loads the latest data
    sessionStorage.removeItem(PROJECT_KEY); // every login asks for the project code
    sessionStorage.setItem('access_token', tokens.access);
    sessionStorage.setItem('refresh_token', tokens.refresh);
    this.accessTokenSubject.next(tokens.access);
  }

  /** Second step of the login (every user): the server checks the code against Project Configuration. */
  openProject(projectCode: string): Observable<{ project_code: string; client_name: string }> {
    return this.http.post<{ project_code: string; client_name: string }>(API_PROJECT_CODE, { project_code: projectCode }).pipe(
      tap(project => {
        this.permissions.clear(); // the menu and rights depend on the project
        sessionStorage.setItem(PROJECT_KEY, project.project_code);
      })
    );
  }

  hasProject(): boolean {
    return !!sessionStorage.getItem(PROJECT_KEY);
  }

  /** Is Project 1101 (MM Auto Generate) open in this session? */
  isAutoProject(): boolean {
    return sessionStorage.getItem(PROJECT_KEY) === AUTO_PROJECT;
  }

  // ---------- Sign in with Microsoft (alongside username/password) ----------

  private msalApp?: Promise<IPublicClientApplication>;

  /** Is Microsoft sign-in set up on the server (MS_CLIENT_ID in ex3/.env)? */
  microsoftConfig(): Observable<MicrosoftLoginConfig> {
    return this.http.get<MicrosoftLoginConfig>(API_MS_LOGIN);
  }

  /**
   * Microsoft popup -> Microsoft ID token -> our server checks it and finds the user -> our usual tokens.
   * MSAL is loaded only when used, so the normal login page stays light.
   */
  loginWithMicrosoft(cfg: MicrosoftLoginConfig): Observable<any> {
    return from(this.msal(cfg).then(app => app.loginPopup({
      scopes: ['openid', 'profile', 'email'],
      prompt: 'select_account',
      redirectUri: window.location.origin + MS_REDIRECT_PATH,
    }))).pipe(
      switchMap(result => this.http.post<any>(API_MS_LOGIN, { id_token: result.idToken })),
      tap(tokens => this.storeTokens(tokens))
    );
  }

  private msal(cfg: MicrosoftLoginConfig): Promise<IPublicClientApplication> {
    if (!this.msalApp) {
      this.msalApp = import('@azure/msal-browser').then(m => m.createStandardPublicClientApplication({
        auth: { clientId: cfg.client_id, authority: cfg.authority, redirectUri: window.location.origin + MS_REDIRECT_PATH },
        // sessionStorage: cleared by logout() together with our own tokens
        cache: { cacheLocation: 'sessionStorage' },
      }));
      this.msalApp.catch(() => this.msalApp = undefined);   // allow a retry after a failed start
    }
    return this.msalApp;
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
    this.reportSession.clear();
    sessionStorage.clear();
    this.router.navigate(['/login']);
  }

  isLoggedIn(): boolean {
    return !!sessionStorage.getItem('access_token');
  }
}
