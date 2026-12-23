import { Component, OnInit } from '@angular/core';
import { ConfirmationService } from 'primeng/api';
import { SharedModule } from '../../shared/shared-module';
import { NotificationService } from '../../services/notification-service';
import { AssignmentClass, ClassAssignmentOverview, WorkflowService } from '../../services/workflow.service';

interface SplitRow { user_id: number | null; count: number | null; }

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
 *   - Split: gives a number of the (one) selected class's unassigned materials to each of several members.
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
    const taken = this.selected.filter(c => c.assigned > 0);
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
    if (!c.remaining) { this.notify.warn('Nothing left', `All materials of ${c.class_name} are assigned.`); return; }
    this.splitClass = c;
    this.splitRows = [{ user_id: this.assignee, count: null }];
    this.splitError = null;
    this.splitOpen = true;
  }

  addSplitRow(): void { this.splitRows = [...this.splitRows, { user_id: null, count: null }]; }

  removeSplitRow(i: number): void { this.splitRows = this.splitRows.filter((_, j) => j !== i); }

  get splitAllocated(): number {
    return this.splitRows.reduce((n, r) => n + (Number(r.count) > 0 ? Math.floor(Number(r.count)) : 0), 0);
  }

  get splitLeft(): number { return (this.splitClass?.remaining ?? 0) - this.splitAllocated; }

  /** Validation message of the Split dialog, or null when it can be saved. */
  get splitProblem(): string | null {
    if (!this.splitRows.length) return 'Add at least one user.';
    for (const r of this.splitRows) {
      if (!r.user_id) return 'Select a user on every row.';
      const n = Number(r.count);
      if (!Number.isInteger(n) || n <= 0) return 'Enter a whole number of materials (at least 1) on every row.';
    }
    if (this.splitLeft < 0) {
      return `Only ${this.splitClass!.remaining.toLocaleString()} materials are unassigned: remove ` +
        `${(-this.splitLeft).toLocaleString()}.`;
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
