import { Component, OnInit } from '@angular/core';
import { NgForm } from '@angular/forms';
import { ConfirmationService } from 'primeng/api';
import { SharedModule } from '../../shared/shared-module';
import { AdminService, AppRole, AppUser } from '../../services/admin.service';
import { NotificationService } from '../../services/notification-service';
import { ErrorHandlerService } from '../../services/error-handler.service';

/** Admin screen: create users, give each a role (user category), reset passwords, bulk-assign roles. */
@Component({
  selector: 'app-user-management',
  imports: [SharedModule],
  templateUrl: './user-management.html',
  styleUrl: './user-management.scss',
})
export class UserManagement implements OnInit {
  users: AppUser[] = [];
  roles: AppRole[] = [];
  selectedUsers: AppUser[] = [];
  roleFilter: number | null = null;
  readonly teams = ['Mechanical', 'Electrical', 'Instrument'];

  // create / edit dialog
  showUserDialog = false;
  editing = false;
  form: AppUser = this.emptyUser();
  formError: string | null = null;

  // reset password dialog
  showPasswordDialog = false;
  passwordUser: AppUser | null = null;
  newPassword = '';
  passwordError: string | null = null;

  // bulk assign
  bulkRoleId: number | null = null;

  constructor(
    private admin: AdminService,
    private notify: NotificationService,
    private errors: ErrorHandlerService,
    private confirm: ConfirmationService,
  ) {}

  ngOnInit(): void {
    this.loadRoles();
    this.loadUsers();
  }

  loadUsers(): void {
    this.admin.getUsers(this.roleFilter ?? undefined).subscribe({
      next: users => { this.users = users; this.selectedUsers = []; },
      error: err => this.errors.handleError(err, null, 'Load users failed'),
    });
  }

  loadRoles(): void {
    this.admin.getRoles().subscribe({
      next: roles => this.roles = roles,
      error: err => this.errors.handleError(err, null, 'Load roles failed'),
    });
  }

  openNew(): void {
    this.form = this.emptyUser();
    this.editing = false;
    this.formError = null;
    this.showUserDialog = true;
  }

  openEdit(user: AppUser): void {
    this.form = { ...user, password: '' };
    this.editing = true;
    this.formError = null;
    this.showUserDialog = true;
  }

  saveUser(f: NgForm): void {
    f.form.markAllAsTouched();
    if (f.invalid) return;
    this.formError = null;
    const payload: Partial<AppUser> = {
      username: this.form.username.trim(),
      first_name: this.form.first_name ?? '',
      last_name: this.form.last_name ?? '',
      email: this.form.email ?? '',
      role: this.form.role ?? null,
      team: this.form.team ?? '',
      is_active: this.form.is_active ?? true,
    };
    const request = this.editing && this.form.id
      ? this.admin.updateUser(this.form.id, payload)
      : this.admin.createUser({ ...payload, password: this.form.password } as AppUser);

    request.subscribe({
      next: () => {
        this.notify.success(this.editing ? 'User updated' : 'User created', payload.username);
        this.showUserDialog = false;
        this.refresh();
      },
      error: err => this.errors.handleAndAssign(err, msg => this.formError = msg, 'Save user failed'),
    });
  }

  toggleActive(user: AppUser): void {
    if (!user.id) return;
    if (user.is_active) {
      this.confirm.confirm({
        header: 'Deactivate user',
        message: `Deactivate "${user.username}"? They will no longer be able to log in.`,
        icon: 'pi pi-exclamation-triangle',
        rejectButtonProps: { label: 'No', severity: 'secondary', outlined: true },
        acceptButtonProps: { label: 'Deactivate', severity: 'danger' },
        accept: () => this.admin.deactivateUser(user.id!).subscribe({
          next: () => { this.notify.success('User deactivated', user.username); this.refresh(); },
          error: err => this.errors.handleError(err, null, 'Deactivate failed'),
        }),
      });
    } else {
      this.admin.updateUser(user.id, { is_active: true }).subscribe({
        next: () => { this.notify.success('User activated', user.username); this.refresh(); },
        error: err => this.errors.handleError(err, null, 'Activate failed'),
      });
    }
  }

  openPassword(user: AppUser): void {
    this.passwordUser = user;
    this.newPassword = '';
    this.passwordError = null;
    this.showPasswordDialog = true;
  }

  savePassword(): void {
    if (!this.passwordUser?.id || !this.newPassword) return;
    this.admin.resetPassword(this.passwordUser.id, this.newPassword).subscribe({
      next: () => {
        this.notify.success('Password updated', this.passwordUser!.username);
        this.showPasswordDialog = false;
      },
      error: err => this.errors.handleAndAssign(err, msg => this.passwordError = msg, 'Reset password failed'),
    });
  }

  assignSelected(): void {
    if (!this.bulkRoleId || !this.selectedUsers.length) return;
    const ids = this.selectedUsers.map(u => u.id!).filter(Boolean);
    this.admin.assignUsers(this.bulkRoleId, ids).subscribe({
      next: res => {
        this.notify.success('Role assigned', res.detail);
        this.bulkRoleId = null;
        this.refresh();
      },
      error: err => this.errors.handleError(err, null, 'Assign role failed'),
    });
  }

  roleName(id: number | null | undefined): string {
    return this.roles.find(r => r.id === id)?.name ?? '—';
  }

  private refresh(): void {
    this.loadUsers();
    this.loadRoles(); // user counts change
  }

  private emptyUser(): AppUser {
    return { username: '', first_name: '', last_name: '', email: '', role: null, team: '', is_active: true, password: '' };
  }
}
