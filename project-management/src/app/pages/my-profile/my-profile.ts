import { Component, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { AccountService, MyAccount, fullName, initials } from '../../services/account.service';

/** My Profile (profile menu): read-only business identity. Editable details are in Account Settings. */
@Component({
  selector: 'app-my-profile',
  imports: [SharedModule, RouterLink],
  templateUrl: './my-profile.html',
  styleUrls: ['../../shared/_account-page.scss', './my-profile.scss'],
})
export class MyProfile implements OnInit {
  account: MyAccount | null = null;
  name = '';
  initials = '';
  loadFailed = false;

  constructor(protected accounts: AccountService) {}

  ngOnInit(): void {
    this.accounts.get().subscribe({
      next: a => { this.account = a; this.name = fullName(a); this.initials = initials(this.name); },
      error: () => this.loadFailed = true,
    });
  }
}
