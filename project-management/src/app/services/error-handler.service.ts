import { Injectable } from '@angular/core';
import { NotificationService } from './notification-service';
import { Router } from '@angular/router';

@Injectable({
  providedIn: 'root',
})
export class ErrorHandlerService {
  constructor(private notify: NotificationService, private router: Router) {}

 parseError(error: any): string {
    if (error?.error) {
      const err = error.error;

      if (typeof err === 'string') {
        return err;
      } else if (typeof err === 'object') {
        // If it's an array of strings, join them
        if (Array.isArray(err)) {
          if (err.every(e => typeof e === 'string')) return err.join('\n');
          return JSON.stringify(err, null, 2);
        }

        // If object values are simple strings or arrays of strings, join them nicely
        const vals = Object.values(err);
        const simple = vals.every(v => typeof v === 'string' || (Array.isArray(v) && v.every(x => typeof x === 'string')));
        if (simple) {
          return vals
            .map(v => Array.isArray(v) ? v.join(' ') : v)
            .join('\n');
        }

        // Fallback: return a readable JSON string so callers don't see [object Object]
        try {
          return JSON.stringify(err, null, 2);
        } catch (e) {
          return String(err);
        }
      }
    }
    
    return 'An unexpected error occurred.';
  }

  /**
   * Handle the error: parse it, notify user, and return the message string.
   */
  handle(error: any, title = 'Error'): string {
    const message = this.parseError(error);

    // If token is invalid/expired, force redirect to login so user can re-authenticate
    const isTokenIssue = /token_not_valid|token is expired|Token is expired|Token is invalid/i.test(message);
    if (isTokenIssue) {
      try { this.notify.error('Session expired', message); } catch (e) {}
      try { this.router.navigate(['/login']); } catch (e) {}
      return message;
    }

    // If backend returned Forbidden (403) or message indicates permission denied,
    // redirect user to the Unauthorized page.
    const status = error?.status || error?.statusCode;
    const isPermissionDenied = /You do not have permission to perform this action\.?/i.test(message);
    if (status === 403 || isPermissionDenied) {
      try { this.notify.error(title, message); } catch (e) {}
      try { this.router.navigate(['/unauthorized']); } catch (e) {}
      return message;
    }

    try {
      this.notify.error(title, message);
    } catch (e) {
      // ignore notify errors
    }
    return message;
  }


  public handleError(error: any, _showMessage: any, title = 'item category') {
    const message = this.parseError(error);
    const isTokenIssue = /token_not_valid|token is expired|Token is expired|Token is invalid/i.test(message);
    if (isTokenIssue) {
      try { this.notify.error('Session expired', message); } catch (e) {}
      try { this.router.navigate(['/login']); } catch (e) {}
      return;
    }
    // This assignment only affects the local parameter `_showMessage`, not the caller.
    _showMessage = message;
    // Redirect on forbidden/permission denied
    const status = error?.status || error?.statusCode;
    const isPermissionDenied = /You do not have permission to perform this action\.?/i.test(message);
    if (status === 403 || isPermissionDenied) {
      try { this.notify.error(title, message); } catch (e) {}
      try { this.router.navigate(['/unauthorized']); } catch (e) {}
      return;
    }

    if (message) this.notify.error(title, message);
  }


  public handleAndAssign(error: any, assignFn?: (msg: string | null) => void, title = 'Error'): string {
    const message = this.parseError(error);

    const isTokenIssue = /token_not_valid|token is expired|Token is expired|Token is invalid/i.test(message);
    if (isTokenIssue) {
      try { this.notify.error('Session expired', message); } catch (e) {}
      try { this.router.navigate(['/login']); } catch (e) {}
      if (assignFn) {
        try { assignFn(message); } catch (e) {}
      }
      return message;
    }
    // Redirect on forbidden/permission denied
    const status = error?.status || error?.statusCode;
    const isPermissionDenied = /You do not have permission to perform this action\.?/i.test(message);
    if (status === 403 || isPermissionDenied) {
      try { this.notify.error(title, message); } catch (e) {}
      try { this.router.navigate(['/unauthorized']); } catch (e) {}
      if (assignFn) {
        try { assignFn(message); } catch (e) {}
      }
      return message;
    }

    try {
      this.notify.error(title, message);
    } catch (e) {
      // ignore
    }
    if (assignFn) {
      try {
        assignFn(message);
      } catch (e) {
        // ignore assignment errors
      }
    }
    return message;
  }
}
