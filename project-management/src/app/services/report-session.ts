import { Injectable } from '@angular/core';

const STORAGE_KEY = 'report-session';

/** Where a details table was when its rows arrived (value-addition: also the Discipline they were loaded for). */
export interface ReportTablePage {
  first: number;
  rows: number;
  discipline?: string | null;
}

/** What the Report screen needs to show its loaded data again without asking the server. */
export interface ReportSnapshot {
  activeTab: string | number | undefined;
  duplicateTab: string;
  selectedDiscipline: string | null;
  /** Refresh shown (Admin); absent in older saved copies */
  canRefresh?: boolean;
  loadedAt: { [tab: string]: string };
  /** per table that has data: its page and the component fields with its data */
  tables: { [table: string]: { page: ReportTablePage; fields: { [name: string]: any } } };
}

/**
 * Loaded Report data, kept for the login session: in memory (Report's header tab closed and opened again) and in this
 * browser tab's sessionStorage (browser refresh). AuthService clears it at every login and logout, so a new session
 * always loads the latest data and never sees another user's.
 */
@Injectable({ providedIn: 'root' })
export class ReportSession {
  private snapshot: ReportSnapshot | null = null;

  save(snapshot: ReportSnapshot): void {
    this.snapshot = snapshot;
    try {
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(snapshot));
    } catch {
      // storage full / blocked: the memory copy still works; drop an older stored copy, so a refresh loads fresh data
      this.removeStored();
    }
  }

  load(): ReportSnapshot | null {
    if (this.snapshot) return this.snapshot;
    try {
      const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) || 'null');
      return saved?.tables ? saved : null;
    } catch {
      return null;   // unreadable: load from the server
    }
  }

  clear(): void {
    this.snapshot = null;
    this.removeStored();
  }

  private removeStored(): void {
    try { sessionStorage.removeItem(STORAGE_KEY); } catch { /* storage blocked */ }
  }
}
