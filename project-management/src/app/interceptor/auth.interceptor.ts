import { Injectable } from '@angular/core';
import {
  HttpEvent, HttpInterceptor, HttpHandler, HttpRequest, HttpErrorResponse
} from '@angular/common/http';
import { Observable, BehaviorSubject, throwError } from 'rxjs';
import { catchError, switchMap, filter, take } from 'rxjs/operators';
import { API_LOGOUT, API_MS_LOGIN, AuthService } from '../services/auth.service';
import { Router } from '@angular/router';

@Injectable()
export class AuthInterceptor implements HttpInterceptor {
  private isRefreshing = false;
  private refreshTokenSubject: BehaviorSubject<string | null> = new BehaviorSubject<string | null>(null);

  constructor(private authService: AuthService,private router: Router) {}

  intercept(req: HttpRequest<any>, next: HttpHandler): Observable<HttpEvent<any>> {
    // Logout call: never add a token, refresh or log out again (avoids loops).
    // Microsoft sign-in: its 401/403 explain why sign-in failed; they are not an expired session.
    if (req.url === API_LOGOUT || req.url === API_MS_LOGIN) {
      return next.handle(req);
    }
    const accessToken = this.authService.getAccessToken();
    let authReq = req;
    if (accessToken) {
      authReq = this.addToken(req, accessToken);
    }

    return next.handle(authReq).pipe(
      catchError(err => {
        if (err instanceof HttpErrorResponse) {
          const body = err.error || {};
          const detail = body?.detail || body?.message || err.message || '';
          const code = body?.code;
          const tokenInvalid = code === 'token_not_valid' || /token is expired|token_not_valid/i.test(detail);

          // If refresh token or access token is invalid/expired, immediately logout and navigate to login
          if (tokenInvalid) {
            try { this.authService.logout('expired'); } catch (e) {}
            try { this.router.navigate(['/login']); } catch (e) {}
            return throwError(() => err);
          }

          if (err.status === 401) {
            return this.handle401Error(authReq, next);
          }
        }
        return throwError(() => err);
      })
    );
  }

  private addToken(request: HttpRequest<any>, token: string) {
    return request.clone({
      headers: request.headers.set('Authorization', `Bearer ${token}`)
    });
  }

  private handle401Error(request: HttpRequest<any>, next: HttpHandler) {
    if (!this.isRefreshing) {
      this.isRefreshing = true;
      this.refreshTokenSubject.next(null);

      return this.authService.refreshToken().pipe(
        switchMap((tokens) => {
          this.isRefreshing = false;
          this.refreshTokenSubject.next(tokens.access);
          return next.handle(this.addToken(request, tokens.access));
        }),
        catchError((err) => {
          this.isRefreshing = false;
          this.authService.logout('expired');
          this.refreshTokenSubject.error(err)
          setTimeout(() => this.router.navigate(['/login']), 10);
          return throwError(() => err);
        })
      );
    } else {
      // return this.refreshTokenSubject.pipe(
      //   filter(token => token != null),
      //   take(1),
      //   switchMap(token => next.handle(this.addToken(request, token!)))
      // );

      // Waiting for refresh token to complete
    return this.refreshTokenSubject.pipe(
      filter(token => token != null),
      take(1),
      switchMap({
        next: (token: string | null) => next.handle(this.addToken(request, token!)),
        error: (err:any) => {
          // 🔥 If refresh failed, logout
          this.authService.logout('expired');
          this.router.navigate(['/login']);
          return throwError(() => err);
        }
      } as any) // workaround for RxJS typing
    );
    }
  }
}
