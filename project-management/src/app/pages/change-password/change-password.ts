import { Component } from '@angular/core';
import { NgForm } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { AccountService, fieldErrors } from '../../services/account.service';
import { NotificationService } from '../../services/notification-service';

type Field = 'current' | 'next' | 'confirm';

/** Change Password (from Account Settings). The server checks the current password and the password rules. */
@Component({
  selector: 'app-change-password',
  imports: [SharedModule, RouterLink],
  templateUrl: './change-password.html',
  styleUrls: ['../../shared/_account-page.scss', './change-password.scss'],
})
export class ChangePassword {
  form: Record<Field, string> = { current: '', next: '', confirm: '' };
  visible: Record<Field, boolean> = { current: false, next: false, confirm: false };
  saving = false;
  /** messages of the server by field */
  errors: Record<string, string> = {};

  readonly fields: { key: Field; label: string; placeholder: string; autocomplete: string }[] = [
    { key: 'current', label: 'Current Password', placeholder: 'Your current password', autocomplete: 'current-password' },
    { key: 'next', label: 'New Password', placeholder: 'Min. 8 characters', autocomplete: 'new-password' },
    { key: 'confirm', label: 'Confirm New Password', placeholder: 'Re-enter new password', autocomplete: 'new-password' },
  ];

  constructor(private accounts: AccountService, private notify: NotificationService, private router: Router) {}

  /** Message under the field, or '' when it is fine. */
  problem(key: Field): string {
    const { current, next, confirm } = this.form;
    switch (key) {
      case 'current': return current ? this.errors['current_password'] ?? '' : 'Enter your current password.';
      case 'next': return !next ? 'Enter a new password.' : next.length < 8 ? 'At least 8 characters.'
        : this.errors['new_password'] ?? '';
      case 'confirm': return !confirm ? 'Re-enter the new password.' : confirm !== next ? 'The passwords do not match.' : '';
    }
  }

  /** The server's message goes away once its field is changed. */
  edited(key: Field): void {
    if (key !== 'confirm') delete this.errors[key === 'current' ? 'current_password' : 'new_password'];
  }

  save(f: NgForm): void {
    if (this.saving) return;
    f.form.markAllAsTouched();
    this.errors = {};
    if (this.fields.some(x => this.problem(x.key))) return;

    this.saving = true;
    this.accounts.save({ current_password: this.form.current, new_password: this.form.next }).subscribe({
      next: () => {
        this.notify.success('Password updated', 'Use your new password the next time you log in.');
        this.router.navigate(['/account-settings']);
      },
      error: err => {
        this.saving = false;
        this.errors = fieldErrors(err) ?? {};
        this.notify.error('Password not updated', Object.values(this.errors)[0] ?? 'Please try again.');
      },
    });
  }
}
