import { Component, OnInit } from '@angular/core';
import { Router, RouterModule } from '@angular/router';
import { CommonModule } from '@angular/common'; 
import { FormsModule } from '@angular/forms';
import { AuthService, MicrosoftLoginConfig } from '../../services/auth.service';

/** Projects offered on the login page; the server checks the code again (ProjectCodeView). */
const PROJECTS = [
  { code: '1100', name: 'ADNOC' },
  { code: '1101', name: 'Material Code Generation' },
];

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

  readonly projects = PROJECTS;
  /** Selected project; '' = none yet. */
  projectCode = '';
  projectBusy = false;
  loginBusy = false;

  /** Logged in, but the project could not be opened (e.g. connection lost or browser refreshed in between). */
  get projectStep(): boolean {
    return this.authService.isLoggedIn() && !this.authService.hasProject() && !this.projectBusy;
  }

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
    if (!this.msConfig || this.msBusy || this.loginBusy || this.projectBusy || !this.projectSelected()) return;
    this.msBusy = true;
    this.error = '';
    this.authService.loginWithMicrosoft(this.msConfig).subscribe({
      next: () => { this.msBusy = false; this.openSelectedProject(); },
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

  private projectSelected(): boolean {
    if (this.projectCode) return true;
    this.error = 'Please select a project.';
    return false;
  }

  /** Login succeeded: open the project chosen in the dropdown. */
  openSelectedProject(): void {
    if (this.projectBusy || !this.projectSelected()) return;
    this.password = '';
    this.projectBusy = true;
    this.error = '';
    this.authService.openProject(this.projectCode).subscribe({
      next: () => { this.projectBusy = false; this.router.navigate(['/']); },
      error: (err) => {
        this.projectBusy = false;
        this.error = err?.status === 401 ? 'Your session has expired. Please log in again.'
          : err?.error?.detail || 'Could not open the project. Please try again.';
      },
    });
  }

  /** Leave the project step, e.g. to log in as another user. */
  backToLogin(): void {
    this.error = '';
    this.authService.logout();
  }

  login() {
    // // Dummy login check
    // if (this.username === 'admin' && this.password === 'admin') {
    //   this.router.navigate(['/home']);
    // } else {
    //   alert('Invalid credentials');
    // }

        if (this.loginBusy || this.projectBusy || this.msBusy || !this.projectSelected()) return;
        this.loginBusy = true;
        this.error = '';
        this.authService.login(this.username, this.password).subscribe({
          next: () => { this.loginBusy = false; this.openSelectedProject(); },
          error: (err) => { this.loginBusy = false; this.error = 'Login failed'; }
        });
  

  }

}
