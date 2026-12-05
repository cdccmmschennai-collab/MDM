import { Component, OnInit } from '@angular/core';
import { Router, RouterModule } from '@angular/router';
import { CommonModule } from '@angular/common'; 
import { FormsModule } from '@angular/forms';
import { AuthService, MicrosoftLoginConfig } from '../../services/auth.service';

@Component({
  selector: 'app-login',
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './login.html',
  styleUrl: './login.scss',
})
export class Login implements OnInit {

  username: string = '';
  password: string = '';
  error = '';

  /** Microsoft sign-in settings from the server; null = not set up (button hidden). */
  msConfig: MicrosoftLoginConfig | null = null;
  msBusy = false;

  constructor(private router: Router,private authService: AuthService) {}

  ngOnInit(): void {
    this.authService.microsoftConfig().subscribe({
      next: cfg => this.msConfig = cfg?.enabled ? cfg : null,
      error: () => this.msConfig = null,     // server without the feature: password login only
    });
  }

  loginWithMicrosoft(): void {
    if (!this.msConfig || this.msBusy) return;
    this.msBusy = true;
    this.error = '';
    this.authService.loginWithMicrosoft(this.msConfig).subscribe({
      next: () => { this.msBusy = false; this.router.navigate(['/']); },
      error: (err) => {
        this.msBusy = false;
        // closing the popup is not an error worth showing
        if (err?.errorCode === 'user_cancelled') return;
        this.error = err?.error?.detail
          || (err?.errorCode === 'popup_window_error' ? 'Allow pop-ups for this site to sign in with Microsoft.' : '')
          || 'Microsoft sign-in failed';
      },
    });
  }

  login() {
    // // Dummy login check
    // if (this.username === 'admin' && this.password === 'admin') {
    //   this.router.navigate(['/home']);
    // } else {
    //   alert('Invalid credentials');
    // }

        this.authService.login(this.username, this.password).subscribe({
          next: () => this.router.navigate(['/']),
          error: (err) => this.error = 'Login failed'
        });
  

  }

}
