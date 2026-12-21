import { Component, OnInit } from '@angular/core';
import { NgForm } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { AccountService, MyAccount, MyAccountChanges, fieldErrors } from '../../services/account.service';
import { NotificationService } from '../../services/notification-service';

/** Edit Details (from Account Settings): the details users may change themselves. */
@Component({
  selector: 'app-edit-details',
  imports: [SharedModule, RouterLink],
  templateUrl: './edit-details.html',
  styleUrls: ['../../shared/_account-page.scss', './edit-details.scss'],
})
export class EditDetails implements OnInit {
  account: MyAccount | null = null;
  loadFailed = false;
  saving = false;
  form = { first_name: '', last_name: '', email: '', personal_email: '', phone: '',
           discipline: null as number | null, current_password: '' };
  /** messages of the server by field */
  errors: Record<string, string> = {};

  constructor(private accounts: AccountService, private notify: NotificationService, private router: Router) {}

  ngOnInit(): void {
    this.accounts.get().subscribe({
      next: a => {
        this.form = { first_name: a.first_name, last_name: a.last_name, email: a.email,
                      personal_email: a.personal_email, phone: a.phone, discipline: a.discipline, current_password: '' };
        this.account = a;
      },
      error: () => this.loadFailed = true,
    });
  }

  /** The server asks for the current password then: Microsoft sign-in finds the user by this email. */
  get emailChanged(): boolean {
    return this.form.email.trim() !== (this.account?.email ?? '');
  }

  save(f: NgForm): void {
    f.form.markAllAsTouched();
    if (f.invalid || this.saving) return;
    const changes: MyAccountChanges = {
      first_name: this.form.first_name.trim(), last_name: this.form.last_name.trim(), discipline: this.form.discipline,
      personal_email: this.form.personal_email.trim(), phone: this.form.phone.trim(),
    };
    if (this.emailChanged) {
      changes.email = this.form.email.trim();
      changes.current_password = this.form.current_password;
    }
    this.saving = true;
    this.errors = {};
    this.accounts.save(changes).subscribe({
      next: () => {
        this.notify.success('Details saved', 'Your details were updated.');
        this.router.navigate(['/account-settings']);
      },
      error: err => {
        this.saving = false;
        this.errors = fieldErrors(err) ?? {};
        this.notify.error('Details not saved', Object.values(this.errors)[0] ?? 'Please try again.');
      },
    });
  }
}
