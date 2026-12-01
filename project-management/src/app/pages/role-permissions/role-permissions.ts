import { Component, OnInit } from '@angular/core';
import { ConfirmationService } from 'primeng/api';
import { SharedModule } from '../../shared/shared-module';
import { AdminService, AppRole, AppUser, RolePermissionRow } from '../../services/admin.service';
import { NotificationService } from '../../services/notification-service';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { PermissionService } from '../../services/permission.service';

type Flag = 'can_view' | 'can_create' | 'can_edit' | 'can_delete' | 'can_export';

/** Admin screen: user categories (roles), their screen-by-screen permissions and their members. */
@Component({
  selector: 'app-role-permissions',
  imports: [SharedModule],
  templateUrl: './role-permissions.html',
  styleUrl: './role-permissions.scss',
})
export class RolePermissions implements OnInit {
  readonly flags: { key: Flag; label: string }[] = [
    { key: 'can_view', label: 'View' },
    { key: 'can_create', label: 'Create' },
    { key: 'can_edit', label: 'Edit' },
    { key: 'can_delete', label: 'Delete' },
    { key: 'can_export', label: 'Export' },
  ];

  roles: AppRole[] = [];
  selectedRole: AppRole | null = null;
  rows: RolePermissionRow[] = [];
  private savedSnapshot = '';
  members: AppUser[] = [];

  // role dialog
  showRoleDialog = false;
  roleForm: AppRole = { name: '', is_admin: false };
  roleError: string | null = null;

  // add members dialog
  showAddMembers = false;
  allUsers: AppUser[] = [];
  usersToAdd: number[] = [];

  constructor(
    private admin: AdminService,
    private notify: NotificationService,
    private errors: ErrorHandlerService,
    private confirm: ConfirmationService,
    private permissions: PermissionService,
  ) {}

  ngOnInit(): void {
    this.loadRoles();
  }

  get dirty(): boolean {
    return JSON.stringify(this.rows) !== this.savedSnapshot;
  }

  loadRoles(selectId?: number): void {
    this.admin.getRoles().subscribe({
      next: roles => {
        this.roles = roles;
        const keep = selectId ?? this.selectedRole?.id;
        const next = roles.find(r => r.id === keep) ?? roles[0] ?? null;
        if (next) this.selectRole(next, true);
      },
      error: err => this.errors.handleError(err, null, 'Load roles failed'),
    });
  }

  selectRole(role: AppRole, force = false): void {
    if (!force && role.id === this.selectedRole?.id) return;
    if (!force && this.dirty) {
      this.confirm.confirm({
        header: 'Unsaved changes',
        message: `Discard unsaved permission changes for "${this.selectedRole?.name}"?`,
        rejectButtonProps: { label: 'Keep editing', severity: 'secondary', outlined: true },
        acceptButtonProps: { label: 'Discard' },
        accept: () => this.selectRole(role, true),
      });
      return;
    }
    this.selectedRole = role;
    this.loadGrid();
    this.loadMembers();
  }

  loadGrid(): void {
    if (!this.selectedRole?.id) return;
    this.admin.getRolePermissions(this.selectedRole.id).subscribe({
      next: rows => { this.rows = rows; this.savedSnapshot = JSON.stringify(rows); },
      error: err => this.errors.handleError(err, null, 'Load permissions failed'),
    });
  }

  loadMembers(): void {
    if (!this.selectedRole?.id) return;
    this.admin.getRoleUsers(this.selectedRole.id).subscribe({
      next: users => this.members = users,
      error: err => this.errors.handleError(err, null, 'Load members failed'),
    });
  }

  // ---- grid helpers ----
  onFlagChange(row: RolePermissionRow, flag: Flag): void {
    if (flag === 'can_view' && !row.can_view) {
      // no access to the screen -> no actions on it either
      row.can_create = row.can_edit = row.can_delete = row.can_export = false;
    } else if (flag !== 'can_view' && row[flag]) {
      row.can_view = true; // any action needs the screen to be visible
    }
  }

  rowAll(row: RolePermissionRow): boolean {
    return this.flags.every(f => row[f.key]);
  }

  setRow(row: RolePermissionRow, value: boolean): void {
    this.flags.forEach(f => row[f.key] = value);
  }

  columnAll(flag: Flag): boolean {
    return this.rows.length > 0 && this.rows.every(r => r[flag]);
  }

  setColumn(flag: Flag, value: boolean): void {
    this.rows.forEach(r => { r[flag] = value; this.onFlagChange(r, flag); });
  }

  resetGrid(): void {
    this.rows = JSON.parse(this.savedSnapshot || '[]');
  }

  saveGrid(): void {
    if (!this.selectedRole?.id) return;
    this.admin.saveRolePermissions(this.selectedRole.id, this.rows).subscribe({
      next: rows => {
        this.rows = rows;
        this.savedSnapshot = JSON.stringify(rows);
        this.notify.success('Permissions saved',
          `${this.selectedRole!.name}: changes apply to its users on their next login.`);
        this.permissions.clear();   // in case the admin edited their own role
        this.permissions.load().subscribe();
      },
      error: err => this.errors.handleError(err, null, 'Save permissions failed'),
    });
  }

  // ---- roles ----
  openNewRole(): void {
    this.roleForm = { name: '', is_admin: false };
    this.roleError = null;
    this.showRoleDialog = true;
  }

  openEditRole(role: AppRole): void {
    this.roleForm = { ...role };
    this.roleError = null;
    this.showRoleDialog = true;
  }

  saveRole(): void {
    const name = this.roleForm.name.trim();
    if (!name) { this.roleError = 'Name is required.'; return; }
    const payload = { name, is_admin: this.roleForm.is_admin };
    const req = this.roleForm.id
      ? this.admin.updateRole(this.roleForm.id, payload)
      : this.admin.createRole(payload);
    req.subscribe({
      next: saved => {
        this.notify.success(this.roleForm.id ? 'Role updated' : 'Role created', saved.name);
        this.showRoleDialog = false;
        this.loadRoles(saved.id);
      },
      error: err => this.errors.handleAndAssign(err, msg => this.roleError = msg, 'Save role failed'),
    });
  }

  deleteRole(role: AppRole): void {
    this.confirm.confirm({
      header: 'Delete role',
      message: `Delete the role "${role.name}"?`,
      icon: 'pi pi-exclamation-triangle',
      rejectButtonProps: { label: 'No', severity: 'secondary', outlined: true },
      acceptButtonProps: { label: 'Delete', severity: 'danger' },
      accept: () => this.admin.deleteRole(role.id!).subscribe({
        next: () => {
          this.notify.success('Role deleted', role.name);
          if (this.selectedRole?.id === role.id) this.selectedRole = null;
          this.loadRoles();
        },
        error: err => this.errors.handleError(err, null, 'Delete role failed'),
      }),
    });
  }

  // ---- members ----
  openAddMembers(): void {
    this.usersToAdd = [];
    this.admin.getUsers().subscribe({
      next: users => {
        const current = new Set(this.members.map(m => m.id));
        this.allUsers = users
          .filter(u => !current.has(u.id))
          .map(u => ({ ...u, label: `${u.username}${u.role_name ? ' (' + u.role_name + ')' : ''}` } as any));
        this.showAddMembers = true;
      },
      error: err => this.errors.handleError(err, null, 'Load users failed'),
    });
  }

  addMembers(): void {
    if (!this.selectedRole?.id || !this.usersToAdd.length) return;
    this.admin.assignUsers(this.selectedRole.id, this.usersToAdd).subscribe({
      next: res => {
        this.notify.success('Members added', res.detail);
        this.showAddMembers = false;
        this.loadRoles(this.selectedRole!.id);
      },
      error: err => this.errors.handleError(err, null, 'Add members failed'),
    });
  }
}
