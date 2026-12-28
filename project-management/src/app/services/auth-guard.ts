import { Injectable } from '@angular/core';
import { CanActivate, CanActivateChild, Router } from '@angular/router';
import { AuthService } from './auth.service';

@Injectable({
  providedIn: 'root',
})
export class AuthGuard implements CanActivate,CanActivateChild  {

  constructor(private auth: AuthService, private router: Router) {}

  canActivate(): boolean {
    // logged in without a project code yet: the login page asks for it
    if (this.auth.isLoggedIn() && this.auth.hasProject()) {
      return true;
    }
    
    this.router.navigate(['/login']);
    return false;
  }

  canActivateChild(): boolean {
    return this.canActivate();
  }
  
}
