import { Component, OnInit } from '@angular/core';
import { ConfirmationService } from 'primeng/api';
import { SharedModule } from '../../shared/shared-module';
import { NotificationService } from '../../services/notification-service';
import {
  AssignmentClass, ClassAssignmentOverview, ClassItems, ClassItemStatus, WorkflowService,
} from '../../services/workflow.service';

interface SplitRow { user_id: number | null; count: number | null; }
type Member = ClassAssignmentOverview['members'][number];

/** User-wise view: one user with the classes (assignments) they have. */
interface UserRow {
  user_id: number;
  user_name: string;
  is_member: boolean;
  materials: number;
  classCount: number;
  items: { class_name: string; count: number; mode: 'FULL' | 'SPLIT' }[];
}

/**
 * Class (Workflow, Team Leader): the classes of the TL's discipline with their material counts. The TL selects
 * classes and either
 *   - Fully Assigned: gives every material of the selected classes to one team member, or
 *   - Split: the TL enters a number of users, picks that many (different) members, and the (one) selected class's
 *     unassigned materials are divided equally between them (remainder one by one to the first users).
 * The server picks the materials, never gives one twice and never more than remain (workflow/assignments.py).
 * Admins and Project Managers see every discipline team's screen, read only.
 */
@Component({
  selector: 'app-class-assignment',
  imports: [SharedModule],
  templateUrl: './class-assignment.html',
  styleUrls: ['../tl-dashboard/tl-dashboard.scss', './class-assignment.scss'],
  providers: [ConfirmationService],
})
export class ClassAssignment implements OnInit {
  data: ClassAssignmentOverview | null = null;
  loading = false;
  error: string | null = null;
  busy = false;

  teamId: number | null = null;
  search = '';
  stateFilter: AssignmentClass['state'] | null = null;
  readonly stateOptions = [
    { label: 'Not assigned', value: 'NONE' },
    { label: 'Fully assigned', value: 'FULL' },
    { label: 'Split', value: 'SPLIT' },
  ];

  selected: AssignmentClass[] = [];
  assignee: number | null = null;

  /** classes = the class table (assign / split); users = the user-wise assigned classes (header button) */
  view: 'classes' | 'users' = 'classes';
  userSearch = '';
  userClassSearch = '';
  private userRowsCache: UserRow[] = [];

  // Split dialog
  splitOpen = false;
  splitClass: AssignmentClass | null = null;
  splitRows: SplitRow[] = [];
  splitError: string | null = null;
  /** number of users the class is split between (the dialog shows this first, then one user dropdown per user) */
  splitUserCount: number | null = null;
  /** user dropdown options per row: the team members not already picked on another row (no duplicates) */
  splitOptions: Member[][] = [];

  // View Items dialog: the material codes of one class, incomplete / completed / all
  itemsOpen = false;
  itemsClass: AssignmentClass | null = null;
  itemsStatus: ClassItemStatus = 'incomplete';
  items: ClassItems | null = null;
  itemsLoading = false;
  itemsError: string | null = null;
  readonly itemStatusOptions: { label: string; value: ClassItemStatus }[] = [
    { label: 'Incomplete', value: 'incomplete' },
    { label: 'Completed', value: 'completed' },
    { label: 'All', value: 'all' },
  ];

  constructor(private workflow: WorkflowService, private notify: NotificationService,
              private confirm: ConfirmationService) {}

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading = true;
    this.workflow.classAssignment(this.teamId).subscribe({
      next: d => {
        this.data = d;
        this.teamId = d.team.id;
        this.loading = false;
        this.error = null;
        // keep the selection on the reloaded rows (counts changed)
        const ids = new Set(this.selected.map(c => c.template_id));
        this.selected = d.classes.filter(c => ids.has(c.template_id));
        this.userRowsCache = ClassAssignment.buildUserRows(d);
      },
      error: err => {
        this.loading = false;
        this.data = null;
        this.error = WorkflowService.message(err, 'Could not load the classes.');
      },
    });
  }

  changeTeam(): void {
    this.selected = [];
    this.assignee = null;
    this.load();
  }

  get canManage(): boolean { return !!this.data?.can_manage; }

  /** Users of the team (and anyone still holding an assignment) with their classes, filtered by the searches. */
  get userRows(): UserRow[] {
    const user = this.userSearch.trim().toUpperCase();
    const words = this.userClassSearch.trim().toUpperCase().split(/\s+/).filter(Boolean);
    return this.userRowsCache.filter(u =>
      (!user || u.user_name.toUpperCase().includes(user)) &&
      (!words.length || u.items.some(i => words.every(w => i.class_name.toUpperCase().includes(w)))));
  }

  private static buildUserRows(d: ClassAssignmentOverview): UserRow[] {
    const rows = new Map<number, UserRow>();
    for (const u of d.users) {
      rows.set(u.user_id, { user_id: u.user_id, user_name: u.user_name, is_member: u.is_member, materials: u.materials,
        classCount: 0, items: [] });
    }
    for (const c of d.classes) {
      for (const a of c.allocations) {
        const row = rows.get(a.user_id);
        if (!row) continue;
        const same = row.items.find(i => i.class_name === c.class_name && i.mode === a.mode);
        if (same) same.count += a.count;                 // two split rows of one class: one chip
        else row.items.push({ class_name: c.class_name, count: a.count, mode: a.mode });
      }
    }
    for (const r of rows.values()) {
      r.items.sort((x, y) => x.class_name.localeCompare(y.class_name));
      r.classCount = new Set(r.items.map(i => i.class_name)).size;
    }
    return [...rows.values()];
  }

  /** reducer for the selected materials total in the template */
  readonly sum = (n: number, c: AssignmentClass) => n + c.total;

  get classes(): AssignmentClass[] {
    const words = this.search.trim().toUpperCase().split(/\s+/).filter(Boolean);
    return (this.data?.classes ?? []).filter(c =>
      (!this.stateFilter || c.state === this.stateFilter) && words.every(w => c.class_name.toUpperCase().includes(w)));
  }

  stateLabel(c: AssignmentClass): string {
    if (c.state === 'FULL') return 'Fully assigned';
    if (c.state === 'SPLIT') return c.remaining ? 'Split (partly)' : 'Split';
    return 'Not assigned';
  }

  stateSeverity(c: AssignmentClass): 'success' | 'warn' | 'info' | 'secondary' {
    if (c.state === 'FULL') return 'success';
    if (c.state === 'SPLIT') return c.remaining ? 'warn' : 'info';
    return 'secondary';
  }

  private memberName(id: number | null): string {
    return this.data?.members.find(m => m.id === id)?.name ?? '';
  }

  // ---------- Fully Assigned ----------

  fullyAssign(): void {
    if (!this.data || !this.canManage) return;
    if (!this.selected.length) { this.notify.warn('Select a class', 'Tick one or more classes to assign.'); return; }
    if (!this.assignee) { this.notify.warn('Select a user', 'Choose the user who receives the classes.'); return; }
    const taken = this.selected.filter(c => c.allocations.length > 0);   // any assignment (also of completed codes)
    if (taken.length) {
      this.notify.warn('Already assigned', `${taken.map(c => c.class_name).join(', ')} already has assignments. ` +
        'Use Split for its remaining materials.');
      return;
    }
    const total = this.selected.reduce((n, c) => n + c.total, 0);
    const who = this.memberName(this.assignee);
    this.confirm.confirm({
      key: 'classAssign',
      header: 'Fully Assigned',
      message: `Assign ${this.selected.length} class(es) – ${total.toLocaleString()} materials – to ${who}?`,
      icon: 'pi pi-users',
      rejectButtonProps: { label: 'Cancel', severity: 'secondary', outlined: true },
      acceptButtonProps: { label: 'Assign' },
      accept: () => {
        this.busy = true;
        this.workflow.assignFull(this.data!.team.id, this.selected.map(c => c.template_id), this.assignee!).subscribe({
          next: r => {
            this.busy = false;
            this.notify.success('Classes assigned', `${r.assigned.toLocaleString()} materials assigned to ${who}.`);
            this.selected = [];
            this.load();
          },
          error: err => { this.busy = false; this.notify.error('Assign failed', WorkflowService.message(err)); },
        });
      },
    });
  }

  // ---------- Split ----------

  openSplit(): void {
    if (!this.data || !this.canManage) return;
    if (this.selected.length !== 1) {
      this.notify.warn('Select one class', 'Tick exactly one class to split it between users.');
      return;
    }
    const c = this.selected[0];
    if (!c.remaining) {
      this.notify.warn('Nothing left', `All materials of ${c.class_name} are assigned or completed.`);
      return;
    }
    this.splitClass = c;
    this.splitUserCount = null;           // the dialog first asks only for the number of users
    this.splitRows = [];
    this.splitOptions = [];
    this.splitError = null;
    this.splitOpen = true;
  }

  /** User count entered: show that many user dropdowns (users already picked stay; the first row defaults to the
   *  user chosen in the Assign-to field) and recompute each user's share. */
  onSplitUserCount(): void {
    this.splitError = null;
    const n = Number(this.splitUserCount);
    // no dropdowns while the count is invalid or larger than the unassigned materials (the warning says why)
    const valid = Number.isInteger(n) && n > 0 && n <= (this.splitClass?.remaining ?? 0);
    const rows = valid ? Math.min(n, this.data?.members.length ?? 0) : 0;
    const keep = this.splitRows.slice(0, rows);
    while (keep.length < rows) keep.push({ user_id: null, count: null });
    if (rows && keep[0].user_id == null && this.assignee != null &&
        !keep.some(r => r.user_id === this.assignee)) {
      keep[0].user_id = this.assignee;
    }
    this.splitRows = keep;
    this.refreshSplit();
  }

  /** A user was picked: refresh the other dropdowns so a user can be chosen only once. */
  onSplitUser(): void {
    this.splitError = null;
    this.refreshSplit();
  }

  /** Equal split of the class's unassigned materials: total / users each, the remainder one by one to the first
   *  users (20 / 3 = 7, 7, 6; 21 / 2 = 11, 10). Every material is given once, none is left out. */
  static splitCounts(total: number, users: number): number[] {
    if (users <= 0 || total <= 0) return [];
    const base = Math.floor(total / users);
    const extra = total % users;
    return Array.from({ length: users }, (_, i) => base + (i < extra ? 1 : 0));
  }

  private refreshSplit(): void {
    const counts = ClassAssignment.splitCounts(this.splitClass?.remaining ?? 0, this.splitRows.length);
    this.splitRows.forEach((r, i) => r.count = counts[i] ?? 0);
    const members = this.data?.members ?? [];
    this.splitOptions = this.splitRows.map((r, i) => {
      const taken = new Set(this.splitRows.filter((o, j) => j !== i && o.user_id != null).map(o => o.user_id));
      return members.filter(m => !taken.has(m.id));
    });
  }

  private static readonly SELECT_USERS = 'Select a user in every User Name dropdown.';

  /** Message shown in the dialog: every problem except "users not picked yet" (the Split button is disabled then). */
  get splitWarning(): string | null {
    const p = this.splitProblem;
    return this.splitUserCount == null || p === ClassAssignment.SELECT_USERS ? null : p;
  }

  get splitAllocated(): number {
    return this.splitRows.reduce((n, r) => n + (Number(r.count) > 0 ? Math.floor(Number(r.count)) : 0), 0);
  }

  get splitLeft(): number { return (this.splitClass?.remaining ?? 0) - this.splitAllocated; }

  /** Validation message of the Split dialog, or null when it can be saved. */
  get splitProblem(): string | null {
    const n = Number(this.splitUserCount);
    if (this.splitUserCount == null || String(this.splitUserCount) === '') return 'Enter the number of users.';
    if (!Number.isInteger(n) || n < 1) return 'Enter a whole number of users (at least 1).';
    const remaining = this.splitClass?.remaining ?? 0;
    if (n > remaining) {
      return `Only ${remaining.toLocaleString()} material(s) are unassigned, so every user cannot get at least one: ` +
        `reduce the user count to ${remaining.toLocaleString()} or fewer.`;
    }
    const members = this.data?.members.length ?? 0;
    if (n > members) return `The team has only ${members} member(s): reduce the user count.`;
    if (this.splitRows.some(r => !r.user_id)) return ClassAssignment.SELECT_USERS;
    if (new Set(this.splitRows.map(r => r.user_id)).size !== this.splitRows.length) {
      return 'Each user can be selected only once.';
    }
    if (this.splitRows.some(r => !r.count || r.count < 1) || this.splitLeft !== 0) {
      return 'The materials could not be divided between the users.';
    }
    return null;
  }

  saveSplit(): void {
    if (!this.data || !this.splitClass) return;
    this.splitError = this.splitProblem;
    if (this.splitError) return;
    const c = this.splitClass;
    this.busy = true;
    this.workflow.assignSplit(this.data.team.id, c.template_id,
      this.splitRows.map(r => ({ user_id: r.user_id!, count: Number(r.count) }))).subscribe({
      next: r => {
        this.busy = false;
        this.splitOpen = false;
        this.notify.success('Class split', `${r.assigned.toLocaleString()} materials of ${c.class_name} assigned. ` +
          `${(c.remaining - r.assigned).toLocaleString()} remain unassigned.`);
        this.load();
      },
      error: err => { this.busy = false; this.splitError = WorkflowService.message(err, 'Split failed.'); },
    });
  }

  // ---------- View Items: completed / incomplete material codes of one class ----------

  /** Toolbar button (one class ticked) or the Completed count of a row (every viewer, also read-only). */
  openItems(c?: AssignmentClass, status: ClassItemStatus = 'incomplete'): void {
    const cls = c ?? (this.selected.length === 1 ? this.selected[0] : null);
    if (!this.data || !cls) {
      this.notify.warn('Select one class', 'Tick exactly one class to view its items.');
      return;
    }
    this.itemsClass = cls;
    this.itemsStatus = status;
    this.itemsOpen = true;
    this.loadItems();
  }

  loadItems(): void {
    if (!this.data || !this.itemsClass) return;
    this.itemsLoading = true;
    this.itemsError = null;
    this.items = null;
    this.workflow.classItems(this.data.team.id, this.itemsClass.template_id, this.itemsStatus).subscribe({
      next: r => { this.items = r; this.itemsLoading = false; },
      error: err => {
        this.itemsLoading = false;
        this.itemsError = WorkflowService.message(err, 'Could not load the items.');
      },
    });
  }

  // ---------- remove an assignment ----------

  unassign(c: AssignmentClass, a: AssignmentClass['allocations'][number]): void {
    if (!this.data || !this.canManage) return;
    this.confirm.confirm({
      key: 'classAssign',
      header: 'Remove assignment',
      message: `Take ${a.count.toLocaleString()} materials of ${c.class_name} back from ${a.user_name}? ` +
        'They become unassigned again.',
      icon: 'pi pi-exclamation-triangle',
      rejectButtonProps: { label: 'Cancel', severity: 'secondary', outlined: true },
      acceptButtonProps: { label: 'Remove', severity: 'danger' },
      accept: () => this.workflow.unassign(this.data!.team.id, a.id).subscribe({
        next: () => { this.notify.success('Assignment removed', `${c.class_name}: ${a.user_name}`); this.load(); },
        error: err => this.notify.error('Remove failed', WorkflowService.message(err)),
      }),
    });
  }
}
