import { Component, OnInit, inject } from '@angular/core';
import { ConfirmationService } from 'primeng/api';
import { AuthService } from '../../services/auth.service';
import { SharedModule } from '../../shared/shared-module';
import { NotificationService } from '../../services/notification-service';
import { TeamRow, TeamUser, WorkflowService } from '../../services/workflow.service';

/**
 * Team Management (Admin): the MECH / ELEC / INST teams, each team's Team Leader and its employees.
 * Setting a TL is all it takes to give them the TL Approvals dashboard for that team.
 */
@Component({
  selector: 'app-team-management',
  imports: [SharedModule],
  templateUrl: './team-management.html',
  styleUrl: './team-management.scss',
})
export class TeamManagement implements OnInit {
  teams: TeamRow[] = [];
  users: TeamUser[] = [];
  loading = false;
  /** Project 1101 uses the same teams: they are changed in Project 1100 only (the API refuses it too) */
  readonly viewOnly = inject(AuthService).isAutoProject();

  /** member picker value per team id */
  toAdd: Record<number, number[]> = {};
  /** picker options per team id, rebuilt when teams or users change (not computed in the template) */
  opts: Record<number, { leaders: (TeamUser & { label: string })[]; members: (TeamUser & { label: string })[] }> = {};

  newTeamOpen = false;
  newCode = '';
  newName = '';
  /** "only the Admin can create a team" popup */
  adminOnlyOpen = false;

  constructor(private workflow: WorkflowService, private notify: NotificationService,
              private confirm: ConfirmationService) {}

  ngOnInit(): void {
    this.load();
  }

  load(): void {
    this.loading = true;
    this.workflow.teams().subscribe({
      next: teams => { this.teams = teams; this.loading = false; this.rebuild(); },
      error: err => { this.loading = false; this.notify.error('Load failed', WorkflowService.message(err)); },
    });
    if (this.viewOnly) return;
    this.workflow.teamUsers().subscribe({
      next: users => { this.users = users; this.rebuild(); },
      error: err => this.notify.error('Load users failed', WorkflowService.message(err)),
    });
  }

  private replace(team: TeamRow): void {
    this.teams = this.teams.map(t => t.id === team.id ? team : t);
    // users' team / TL labels changed: reload the pickers
    this.rebuild();
    this.workflow.teamUsers().subscribe(users => { this.users = users; this.rebuild(); });
  }

  private rebuild(): void {
    this.opts = {};
    for (const team of this.teams) {
      this.opts[team.id] = { leaders: this.leaderOptions(team), members: this.memberOptions(team) };
    }
  }

  userLabel(u: TeamUser): string {
    const where = u.leads.length ? `TL of ${u.leads.join(', ')}` : u.team ? `in ${u.team}` : '';
    return where ? `${u.name} (${u.username}) — ${where}` : `${u.name} (${u.username})`;
  }

  /** TL candidates: anyone not in a team (an employee must leave their team before becoming a TL). */
  leaderOptions(team: TeamRow): (TeamUser & { label: string })[] {
    return this.users.filter(u => !u.team || u.id === team.leader?.id).map(u => ({ ...u, label: this.userLabel(u) }));
  }

  /** Member candidates: not a TL, not already in this team (users of other teams are moved). */
  memberOptions(team: TeamRow): (TeamUser & { label: string })[] {
    const inTeam = new Set(team.members.map(m => m.id));
    return this.users.filter(u => !u.leads.length && !inTeam.has(u.id)).map(u => ({ ...u, label: this.userLabel(u) }));
  }

  setLeader(team: TeamRow, userId: number | null): void {
    if ((team.leader?.id ?? null) === userId) return;
    const user = this.users.find(u => u.id === userId);
    const run = () => this.workflow.setLeader(team.id, userId).subscribe({
      next: t => {
        this.replace(t);
        this.notify.success('Team Leader updated', userId
          ? `${user?.name} now has the ${team.code} approval dashboard.` : `${team.code} has no Team Leader.`);
      },
      error: err => { this.notify.error('Update failed', WorkflowService.message(err)); this.load(); },
    });
    if (team.pending_count && team.leader) {
      this.confirm.confirm({
        header: 'Change Team Leader',
        message: `${team.pending_count} pending request(s) of ${team.code} will move to the new Team Leader. Continue?`,
        icon: 'pi pi-exclamation-triangle',
        accept: run,
        reject: () => this.load(),
      });
    } else {
      run();
    }
  }

  addMembers(team: TeamRow): void {
    const ids = this.toAdd[team.id] || [];
    if (!ids.length) return;
    const moving = this.users.filter(u => ids.includes(u.id) && u.team && u.team !== team.code);
    const run = () => this.workflow.addMembers(team.id, ids).subscribe({
      next: t => { this.toAdd[team.id] = []; this.replace(t); this.notify.success('Members added', `${ids.length} user(s) added to ${team.code}.`); },
      error: err => this.notify.error('Add failed', WorkflowService.message(err)),
    });
    if (moving.length) {
      this.confirm.confirm({
        header: 'Move employees',
        message: `${moving.map(u => `${u.name} (${u.team})`).join(', ')} will move to ${team.code}. ` +
          'Requests they already submitted stay with their current Team Leader.',
        icon: 'pi pi-info-circle',
        accept: run,
      });
    } else {
      run();
    }
  }

  removeMember(team: TeamRow, member: { id: number; name: string }): void {
    this.confirm.confirm({
      header: 'Remove from team',
      message: `Remove ${member.name} from ${team.code}? They will not be able to submit changes until they are in a team.`,
      icon: 'pi pi-exclamation-triangle',
      accept: () => this.workflow.removeMember(team.id, member.id).subscribe({
        next: t => this.replace(t),
        error: err => this.notify.error('Remove failed', WorkflowService.message(err)),
      }),
    });
  }

  toggleActive(team: TeamRow): void {
    this.workflow.updateTeam(team.id, { is_active: !team.is_active }).subscribe({
      next: t => this.replace(t),
      error: err => this.notify.error('Update failed', WorkflowService.message(err)),
    });
  }

  /** "New team": the form for the Admin, a message for anyone else (Team Leaders...). The API refuses them too. */
  openNewTeam(): void {
    // asked again on each click: the cached answer may be of the user logged in before on this browser tab
    this.workflow.refreshMe();
    this.workflow.me().subscribe(me => {
      if (me && !me.is_admin) this.adminOnlyOpen = true;
      else this.newTeamOpen = true;      // no answer (null): the form as before, the API still decides
    });
  }

  createTeam(): void {
    this.workflow.createTeam(this.newCode, this.newName).subscribe({
      next: t => {
        this.teams = [...this.teams, t].sort((a, b) => a.code.localeCompare(b.code));
        this.rebuild();
        this.newTeamOpen = false;
        this.newCode = this.newName = '';
        this.notify.success('Team created', `${t.code} – ${t.name}`);
      },
      error: err => this.notify.error('Create failed', WorkflowService.message(err)),
    });
  }
}
