import { Component } from '@angular/core';
import { Router, RouterModule } from '@angular/router';
import { CommonModule } from '@angular/common'; 
import { FormsModule } from '@angular/forms';
import { AuthService } from '../../services/auth.service';

@Component({
  selector: 'app-login',
  imports: [CommonModule, FormsModule, RouterModule],
  templateUrl: './login.html',
  styleUrl: './login.scss',
})
export class Login {

  username: string = '';
  password: string = '';
  error = '';

  constructor(private router: Router,private authService: AuthService) {}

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
