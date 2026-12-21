import { Component, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { AccountService, MyAccount, fullName } from '../../services/account.service';

/** Account Settings (profile menu): read-only sign-in identity; links to Edit Details and Change Password. */
@Component({
  selector: 'app-account-settings',
  imports: [SharedModule, RouterLink],
  templateUrl: './account-settings.html',
  styleUrl: '../../shared/_account-page.scss',
})
export class AccountSettings implements OnInit {
  account: MyAccount | null = null;
  name = '';
  loadFailed = false;

  constructor(protected accounts: AccountService) {}

  ngOnInit(): void {
    this.accounts.get().subscribe({
      next: a => { this.account = a; this.name = fullName(a); },
      error: () => this.loadFailed = true,
    });
  }
}
