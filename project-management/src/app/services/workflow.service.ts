import { Injectable } from '@angular/core';
import { HttpClient, HttpContext, HttpParams } from '@angular/common/http';
import { Observable, of } from 'rxjs';
import { catchError, shareReplay } from 'rxjs/operators';
import { environment } from '../../environments/environment';
import { NO_LOADER } from '../interceptor/loader.interceptor';

/**
 * Employee -> Team Leader -> Project Manager approval of material changes (backend: ex3/workflow, /api/workflow/).
 *
 * mode 'direct'  : saves write the material record as before (admins, Team Leaders, or the workflow is off)
 * mode 'request' : Save Draft keeps a private draft, Submit sends it to the employee's Team Leader
 */
export type WorkflowMode = 'direct' | 'request';
export type RequestStatus = 'DRAFT' | 'SUBMITTED' | 'PENDING_PM' | 'APPROVED' | 'REJECTED' | 'WITHDRAWN';

export interface TeamBrief {
  id: number;
  code: string;
  name: string;
  leader: { id: number; name: string } | null;
}

export interface WorkflowMe {
  enforced: boolean;
  mode: WorkflowMode;
  is_admin: boolean;
  is_team_leader: boolean;
  is_project_manager: boolean;
  led_teams: { id: number; code: string; name: string }[];
  team: TeamBrief | null;
}

export interface ChangeRequestRow {
  id: number;
  employee_name: string;
  material_code: string;
  material_name: string;
  current_material_name: string;
  /** TL Approvals list only: the material's class (noun + modifiers) */
  class_name?: string;
  template_id: number;
  team_code: string | null;
  status: RequestStatus;
  status_label: string;
  revision: number;
  submitted_at: string | null;
  decided_at: string | null;
  reviewer_name: string;
  remarks: string;
  created_at: string;
  updated_at: string;
  selection: { noun: number | null; modifier1: number | null; modifier2: number | null; modifier3: number | null };
  /** Project 1101 only: id of the material (ProjectMaterialEntry) */
  project_material?: number;
  /** the TL's approval, once the request went on to the Project Manager */
  tl_reviewer_name: string;
  tl_decided_at: string | null;
  tl_remarks: string;
}

export interface WorkflowEventRow {
  id: number;
  request: number | null;
  material_code: string | null;
  team_code: string | null;
  action: string;
  action_label: string;
  actor_name: string;
  subject_name: string;
  from_status: string;
  to_status: string;
  remarks: string;
  at: string;
}

/** One user on one day (ex3/workflow/user_history.py). target / pending: null for users without a daily target. */
export interface UserHistoryRow {
  user_id: number; username: string; user_name: string; role: string | null;
  date: string;
  login_time: string | null;
  /** null while the last session has no logout: it is still open, or was left at last_active */
  logout_time: string | null;
  last_active: string | null;
  session_open: boolean;
  target: number | null;
  target_completed: boolean | null;
  completed: number;
  pending: number | null;
  working_seconds: number;
  activities: number;
}

export interface UserHistoryPage extends Page<UserHistoryRow> {
  /** users the filter can offer */
  users: { id: number; name: string }[];
  can_set_targets: boolean;
}

/** Users whose daily target the logged-in TL / admin may set, with today's target. */
export interface UserTargets { today: string; users: { id: number; name: string; target: number }[]; }

export interface UserHistoryDetail {
  summary: UserHistoryRow;
  activities: (Pick<WorkflowEventRow, 'at' | 'action' | 'action_label' | 'material_code' | 'subject_name' | 'from_status'
    | 'to_status' | 'remarks'>)[];
}

export interface DiffRow { field: string; label: string; current: string; proposed: string; changed: boolean; }
export interface AttrDiffRow {
  attribute_id: number; attribute: string; current: string; proposed: string;
  current_url: string; proposed_url: string; change: 'added' | 'removed' | 'changed' | 'same';
}
export interface MfDiffRow {
  manufacturer: string; part_number: string; change: 'added' | 'removed' | 'changed' | 'same';
  field_changes: { label: string; current: string; proposed: string }[];
}

export interface ChangeRequestDetail extends ChangeRequestRow {
  author: { id: number; username: string; name: string };
  payload: any;
  base_modified: string | null;
  events: WorkflowEventRow[];
  diff: {
    is_new_enrichment: boolean;
    mark_completed: boolean;
    header: DiffRow[];
    attributes: AttrDiffRow[];
    manufacturers: MfDiffRow[];
    changed_count: number;
  };
  stale: boolean;
  can_review: boolean;
  is_author: boolean;
}

export interface Page<T> { count: number; page: number; page_size: number; results: T[]; }

export interface TlSummary {
  pending: number;
  /** TL dashboard only: approved by the TL, waiting for the Project Manager */
  with_pm?: number;
  approved: number;
  rejected: number;
  latest_submitted_at: string | null;
  window_days: number;
  teams: TeamBrief[];
}

/** Class screen: one class (template) of the team's discipline, with its materials and who has them. */
export interface AssignmentClass {
  template_id: number;
  class_name: string;
  total: number;
  /** incomplete materials assigned to a user (a completed one counts only under `completed`) */
  assigned: number;
  /** materials already completed (hidden on Material Enrichment Update; never handed out) */
  completed: number;
  /** materials neither completed nor assigned: what Fully Assigned / Split can still give out */
  remaining: number;
  /** NONE = nothing assigned, FULL = fully assigned to one user, SPLIT = split between users (maybe not all yet) */
  state: 'NONE' | 'FULL' | 'SPLIT';
  allocations: { id: number; user_id: number; user_name: string; count: number; mode: 'FULL' | 'SPLIT' }[];
}

export interface ClassAssignmentOverview {
  team: { id: number; code: string; name: string; discipline: string; leader: string | null };
  /** true for the team's own TL only (admins / PMs view) */
  can_manage: boolean;
  summary: {
    total_materials: number; total_classes: number; fully_assigned_classes: number; split_classes: number;
    assigned_materials: number; completed_materials: number; remaining_materials: number;
  };
  classes: AssignmentClass[];
  users: { user_id: number; user_name: string; materials: number; classes: string[]; is_member: boolean }[];
  members: { id: number; name: string }[];
  teams: { id: number; code: string; name: string; discipline: string }[];
}

/** Class screen "View Items": the material codes of one class with completed yes / no and the assigned user. */
export type ClassItemStatus = 'incomplete' | 'completed' | 'all';
export interface ClassItems {
  template_id: number;
  class_name: string;
  status: ClassItemStatus;
  count: number;
  items: {
    material_code: string; completed: boolean; assigned_to: string | null;
    /** completed materials only: who completed it and when (YYYY-MM-DD, HH:MM:SS) */
    completed_by: string | null; completed_date: string | null; completed_time: string | null;
    /** remarks of the latest return (TL / PM rejection) of its change requests */
    returned_note: string | null;
  }[];
}

export interface TeamRow {
  id: number;
  code: string;
  name: string;
  is_active: boolean;
  leader: { id: number; username: string; name: string } | null;
  members: { id: number; username: string; name: string }[];
  pending_count: number;
}

export interface TeamUser {
  id: number; username: string; name: string; role: string | null; team: string | null; leads: string[];
}

/** The user's own requests by status (total = their sum, withdrawn ones excluded) and the number of all materials. */
export interface MyWorkSummary {
  drafts: number; submitted: number; returned: number; completed: number; total: number;
  materials: number;
  deleted?: number;        // Project 1101: drafts the user deleted
}

/** The user's work on one day against the daily target. completed = material codes first submitted that day. */
export interface DailyProduction {
  date: string;
  target: number;
  worked: number;
  completed: number;
  percent: number;
  days?: { day: string; count: number }[];   // Project 1101: Material Codes generated per day
  results: {
    id: number; material_code: string; material_name: string; class_name: string; worked_at: string;
    status: RequestStatus; status_label: string;
  }[];
}

/** The user's production of the current week (Monday to Saturday) in the project that is open, per day as Daily Production. */
export interface WeeklyDay { date: string; completed: number; target: number; percent: number; }
export interface WeeklyProduction { project_code: string; from: string; to: string; today: string; days: WeeklyDay[]; }

/** The analysis containers of My Work (ex3/workflow/work_analysis.py). */
export type AnalysisCategory = 'missing-attributes' | 'unchanged-submissions' | 'basic-text' | 'mandatory-pending';

/** count = the container's records; progress = done of base. */
export interface AnalysisFigures { count: number; base: number; done: number; }

export interface WorkAnalysis extends AnalysisFigures {
  date: string | null;                                   // null = all dates
  by_status: { status: string; status_label: string; count: number }[];
  by_date: (AnalysisFigures & { date: string })[];       // always all dates
  total: number;                                         // records of the chosen date and status
  results: {
    material_code: string; material_name: string; class_name: string; date: string; status: string; status_label: string;
    missing?: { attribute: string; mandatory: boolean; value: string }[]; attributes?: number; filled?: number;
    basic_text?: string;
  }[];
}

/** Same limits as Daily Production. Above 85%: green; 50% to 85%: orange; below 50%: red; nothing to measure: none. */
export function progressTone(f: AnalysisFigures): 'green' | 'orange' | 'red' | 'none' {
  if (!f.base) return 'none';
  const percent = f.done * 100 / f.base;
  return percent > 85 ? 'green' : percent >= 50 ? 'orange' : 'red';
}

/** Row of the user's own lists: also the role of the person who approved / returned it. */
export interface MyRequestRow extends ChangeRequestRow { reviewer_role: string; }

export type MaterialStatus = 'SUBMITTED' | 'PENDING_PM' | 'REJECTED' | 'DRAFT' | 'COMPLETED' | 'IN_PROGRESS' | 'NOT_STARTED';

/** One material of All Materials / the New Material Request duplicate check. */
export interface MaterialRow {
  material_code: string;
  short_desc: string;
  class_name: string;
  uom: string;
  discipline: string;
  company_code: string;
  status: MaterialStatus;
  status_label: string;
  selection: ChangeRequestRow['selection'];
}

/** A material of the TL's team rejected by the Project Manager. */
export interface TlNotification { id: number; material_code: string; rejection_notes: string; is_read: boolean; }
export interface TlNotifications { is_team_leader: boolean; unread: number; results: TlNotification[]; }

export interface OpenRequest {
  request: ChangeRequestDetail | null;
  other: { id: number; author: string; status: RequestStatus; status_label: string } | null;
}

@Injectable({ providedIn: 'root' })
export class WorkflowService {
  private base = environment.apiUrl + 'workflow/';
  private me$?: Observable<WorkflowMe | null>;

  constructor(private http: HttpClient) {}

  /** Workflow mode of the logged-in user, loaded once per app load (null if the backend has no workflow). */
  me(): Observable<WorkflowMe | null> {
    if (!this.me$) {
      this.me$ = this.http.get<WorkflowMe>(`${this.base}me/`).pipe(
        catchError(() => of(null)),
        shareReplay(1),
      );
    }
    return this.me$;
  }

  /** Forget the cached mode (e.g. after the Admin changes teams). */
  refreshMe(): void {
    this.me$ = undefined;
  }

  /** Message of a workflow API error ({error, code}). */
  static message(err: any, fallback = 'Something went wrong.'): string {
    const body = err?.error;
    if (typeof body === 'string' && body.trim() && !body.trim().startsWith('<')) return body;
    return body?.error || body?.detail || fallback;
  }

  static code(err: any): string {
    return err?.error?.code || '';
  }

  private params(filter: Record<string, any>): HttpParams {
    let params = new HttpParams();
    Object.entries(filter).forEach(([k, v]) => {
      if (v !== null && v !== undefined && v !== '') params = params.set(k, String(v));
    });
    return params;
  }

  // ---------- employee ----------

  openRequest(itemCode: string, templateId: number): Observable<OpenRequest> {
    return this.http.get<OpenRequest>(`${this.base}requests/open/`,
      { params: this.params({ item_code: itemCode, template_id: templateId }) });
  }

  /** Body of a Material Enrichment save; submit=true also sends it to the Team Leader. */
  save(body: any, submit: boolean): Observable<ChangeRequestRow> {
    return this.http.post<ChangeRequestRow>(`${this.base}requests/save/`, { ...body, submit });
  }

  myRequests(filter: { status?: string; page?: number; page_size?: number }): Observable<Page<MyRequestRow>> {
    return this.http.get<Page<MyRequestRow>>(`${this.base}my-requests/`, { params: this.params(filter) });
  }

  // ---------- My Work dashboard ("user" role) and its screens ----------

  myWorkSummary(): Observable<MyWorkSummary> {
    return this.http.get<MyWorkSummary>(`${this.base}my-work/summary/`);
  }

  /** Project 1100: materials the user still has to work on. Without the page spinner: the card shows its own placeholder. */
  enrichmentPending(): Observable<{ pending: number }> {
    return this.http.get<{ pending: number }>(`${this.base}my-work/pending/`,
      { context: new HttpContext().set(NO_LOADER, true) });
  }

  /** date: YYYY-MM-DD; none = today (the server's date). */
  dailyProduction(date?: string): Observable<DailyProduction> {
    return this.http.get<DailyProduction>(`${this.base}my-work/daily-production/`, { params: this.params({ date }) });
  }

  /** This week, day by day; the card reads it again by itself, so without the page spinner. */
  weeklyProduction(): Observable<WeeklyProduction> {
    return this.http.get<WeeklyProduction>(`${this.base}my-work/weekly-production/`,
      { context: new HttpContext().set(NO_LOADER, true) });
  }

  /** Counts of the analysis containers, for the My Work cards. */
  workAnalysisSummary(): Observable<Record<AnalysisCategory, AnalysisFigures>> {
    return this.http.get<Record<AnalysisCategory, AnalysisFigures>>(`${this.base}my-work/analysis/`);
  }

  workAnalysis(category: AnalysisCategory, filter: { date?: string; status?: string; page?: number; page_size?: number }):
    Observable<WorkAnalysis> {
    return this.http.get<WorkAnalysis>(`${this.base}my-work/analysis/${category}/`, { params: this.params(filter) });
  }

  /** All materials with their current status; search = code or description words. */
  materials(filter: { search?: string; part_number?: string; status?: string | null; page?: number; page_size?: number }):
    Observable<Page<MaterialRow>> {
    return this.http.get<Page<MaterialRow>>(`${this.base}materials/`, { params: this.params(filter) });
  }

  submit(id: number): Observable<ChangeRequestRow> {
    return this.http.post<ChangeRequestRow>(`${this.base}requests/${id}/submit/`, {});
  }

  withdraw(id: number): Observable<ChangeRequestRow> {
    return this.http.post<ChangeRequestRow>(`${this.base}requests/${id}/withdraw/`, {});
  }

  // ---------- any request the user may see ----------

  detail(id: number): Observable<ChangeRequestDetail> {
    return this.http.get<ChangeRequestDetail>(`${this.base}requests/${id}/`);
  }

  // ---------- Team Leader ----------

  tlSummary(): Observable<TlSummary> {
    return this.http.get<TlSummary>(`${this.base}tl/summary/`);
  }

  tlRequests(filter: { status?: string; team?: number | null; search?: string; from?: string; to?: string;
                       page?: number; page_size?: number }): Observable<Page<ChangeRequestRow>> {
    return this.http.get<Page<ChangeRequestRow>>(`${this.base}tl/requests/`, { params: this.params(filter) });
  }

  /** The user's own notifications; loaded in the background, so without the page spinner. */
  notifications(): Observable<TlNotifications> {
    return this.http.get<TlNotifications>(`${this.base}notifications/`,
      { context: new HttpContext().set(NO_LOADER, true) });
  }

  markNotificationsRead(ids: number[]): Observable<{ unread: number }> {
    return this.http.post<{ unread: number }>(`${this.base}notifications/`, { ids },
      { context: new HttpContext().set(NO_LOADER, true) });
  }

  // ---------- Project Manager (requests the TL approved; same shapes as the TL ones) ----------

  pmSummary(): Observable<TlSummary> {
    return this.http.get<TlSummary>(`${this.base}pm/summary/`);
  }

  pmRequests(filter: { status?: string; team?: number | null; search?: string; from?: string; to?: string;
                       page?: number; page_size?: number }): Observable<Page<ChangeRequestRow>> {
    return this.http.get<Page<ChangeRequestRow>>(`${this.base}pm/requests/`, { params: this.params(filter) });
  }

  approve(id: number, remarks: string, force = false): Observable<ChangeRequestRow> {
    return this.http.post<ChangeRequestRow>(`${this.base}requests/${id}/approve/`, { remarks, force });
  }

  reject(id: number, remarks: string): Observable<ChangeRequestRow> {
    return this.http.post<ChangeRequestRow>(`${this.base}requests/${id}/reject/`, { remarks });
  }

  // ---------- Class: discipline TLs assign classes to their team (Admin / PM: view) ----------

  classAssignment(team?: number | null): Observable<ClassAssignmentOverview> {
    return this.http.get<ClassAssignmentOverview>(`${this.base}class-assignment/`, { params: this.params({ team }) });
  }

  assignFull(team: number, templateIds: number[], userId: number): Observable<{ assigned: number }> {
    return this.http.post<{ assigned: number }>(`${this.base}class-assignment/full/`,
      { team, template_ids: templateIds, user_id: userId });
  }

  assignSplit(team: number, templateId: number, allocations: { user_id: number; count: number }[]):
      Observable<{ assigned: number }> {
    return this.http.post<{ assigned: number }>(`${this.base}class-assignment/split/`,
      { team, template_id: templateId, allocations });
  }

  classItems(team: number, templateId: number, status: ClassItemStatus): Observable<ClassItems> {
    return this.http.get<ClassItems>(`${this.base}class-assignment/items/`,
      { params: this.params({ team, template_id: templateId, status }) });
  }

  unassign(team: number, assignmentId: number): Observable<void> {
    return this.http.delete<void>(`${this.base}class-assignment/${assignmentId}/`, { params: this.params({ team }) });
  }

  // ---------- history (Admin, Team Leaders) ----------

  history(filter: Record<string, any>): Observable<Page<WorkflowEventRow>> {
    return this.http.get<Page<WorkflowEventRow>>(`${this.base}history/`, { params: this.params(filter) });
  }

  historyExport(filter: Record<string, any>): Observable<Blob> {
    return this.http.get(`${this.base}history/export/`, { params: this.params(filter), responseType: 'blob' });
  }

  /** Per user and day. */
  userHistory(filter: Record<string, any>): Observable<UserHistoryPage> {
    return this.http.get<UserHistoryPage>(`${this.base}user-history/`, { params: this.params(filter) });
  }

  userHistoryDetail(userId: number, date: string): Observable<UserHistoryDetail> {
    return this.http.get<UserHistoryDetail>(`${this.base}user-history/${userId}/`, { params: this.params({ date }) });
  }

  userTargets(): Observable<UserTargets> {
    return this.http.get<UserTargets>(`${this.base}user-targets/`);
  }

  /** The daily target of these users from `date` on, until another one is set. */
  setUserTargets(userIds: number[], target: number, date: string): Observable<{ updated: number }> {
    return this.http.post<{ updated: number }>(`${this.base}user-targets/`, { user_ids: userIds, target, date });
  }

  // ---------- Admin: teams ----------

  teams(): Observable<TeamRow[]> {
    return this.http.get<TeamRow[]>(`${this.base}teams/`);
  }

  teamUsers(): Observable<TeamUser[]> {
    return this.http.get<TeamUser[]>(`${this.base}teams/users/`);
  }

  createTeam(code: string, name: string): Observable<TeamRow> {
    return this.http.post<TeamRow>(`${this.base}teams/`, { code, name });
  }

  updateTeam(id: number, changes: { name?: string; is_active?: boolean }): Observable<TeamRow> {
    return this.http.patch<TeamRow>(`${this.base}teams/${id}/`, changes);
  }

  setLeader(teamId: number, userId: number | null): Observable<TeamRow> {
    return this.http.post<TeamRow>(`${this.base}teams/${teamId}/leader/`, { user_id: userId });
  }

  addMembers(teamId: number, userIds: number[]): Observable<TeamRow> {
    return this.http.post<TeamRow>(`${this.base}teams/${teamId}/members/`, { user_ids: userIds });
  }

  removeMember(teamId: number, userId: number): Observable<TeamRow> {
    return this.http.delete<TeamRow>(`${this.base}teams/${teamId}/members/${userId}/`);
  }
}

/** p-tag severity of a request or material status. */
export function statusSeverity(status: string): 'info' | 'warn' | 'success' | 'danger' | 'secondary' {
  switch (status) {
    case 'SUBMITTED': return 'warn';
    case 'PENDING_PM': return 'info';
    case 'APPROVED': case 'COMPLETED': return 'success';
    case 'REJECTED': return 'danger';
    case 'DRAFT': case 'IN_PROGRESS': return 'info';
    default: return 'secondary';
  }
}

/** Status names on the "user" role's own screens (My Drafts, Submitted Items, Returned Items). */
export const MY_STATUS_LABEL: Record<string, string> = {
  DRAFT: 'Draft', SUBMITTED: 'Submitted', PENDING_PM: 'Waiting for PM', REJECTED: 'Returned', APPROVED: 'Completed', WITHDRAWN: 'Withdrawn',
};

/** '2026-12-18T10:15:00Z' -> local date and time; '' for null. */
export function formatDateTime(value: string | null | undefined): string {
  if (!value) return '';
  const d = new Date(value);
  return isNaN(d.getTime()) ? value : d.toLocaleString(undefined, {
    year: 'numeric', month: 'short', day: '2-digit', hour: '2-digit', minute: '2-digit',
  });
}

/** Opens a request's material in a new Material Enrichment Update tab (same deep link as Material Code ↗). */
export function editorLink(row: Pick<ChangeRequestRow, 'material_code' | 'selection'>): { commands: any[]; queryParams: Record<string, any> } | null {
  const s = row.selection || {} as ChangeRequestRow['selection'];
  if (!row.material_code || !s.noun) return null;
  return {
    commands: ['/item-master-2', Date.now().toString(36)],
    queryParams: { item: row.material_code, noun: s.noun, m1: s.modifier1 ?? 0, m2: s.modifier2 ?? 0, m3: s.modifier3 ?? 0 },
  };
}
