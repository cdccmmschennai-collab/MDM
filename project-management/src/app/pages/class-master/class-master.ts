import { Component, OnInit } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ApiService } from '../../services/apiservice';
import { ErrorHandlerService } from '../../services/error-handler.service';
import { NotificationService } from '../../services/notification-service';
import { ProjectClass, ProjectMaterialService } from '../../services/project-material.service';

/**
 * Project 1101 > Class: every class with its Class Code (4 digits from 1000, given by the server, never changed).
 * Admins add a class (Noun + Modifiers) and edit; a class from a Project 1100 template: only its name.
 */
@Component({
  selector: 'app-class-master',
  imports: [SharedModule],
  templateUrl: './class-master.html',
  styleUrls: ['../../shared/_project-list-page.scss', './class-master.scss'],
})
export class ClassMasterPage implements OnInit {
  rows: ProjectClass[] = [];
  loading = true;
  search = '';

  nouns: { id: number; noun_name: string }[] = [];
  modifiers: { id: number; modifier_name: string }[] = [];
  private listsLoaded = false;

  dialogOpen = false;
  saving = false;
  error = '';
  form: Partial<ProjectClass> = {};

  constructor(private service: ProjectMaterialService, private api: ApiService, private notify: NotificationService,
    private errors: ErrorHandlerService) {}

  ngOnInit(): void {
    this.service.classes().subscribe({
      next: rows => { this.rows = rows; this.loading = false; },
      error: err => { this.loading = false; this.errors.handle(err, 'Load Failed'); },
    });
  }

  openDialog(row?: ProjectClass): void {
    this.form = row ? { ...row } : { class_name: '', noun: undefined, modifier1: null, modifier2: null, modifier3: null };
    this.error = '';
    this.dialogOpen = true;
    this.loadLists();
  }

  get isNew(): boolean { return !this.form.id; }
  get combinationEditable(): boolean { return this.isNew || !!this.form.can_edit_combination; }

  /** Clearing a modifier also clears the ones after it: they are used in order. */
  onModifierChange(position: 1 | 2 | 3): void {
    if (position < 2 && !this.form.modifier1) this.form.modifier2 = null;
    if (position < 3 && !this.form.modifier2) this.form.modifier3 = null;
  }

  /** Name built from the Noun and Modifiers, used when Class Name is left empty. */
  get builtName(): string {
    const modifier = (id?: number | null) => this.modifiers.find(m => m.id === id)?.modifier_name;
    return [this.nouns.find(n => n.id === this.form.noun)?.noun_name, modifier(this.form.modifier1),
      modifier(this.form.modifier2), modifier(this.form.modifier3)].filter(Boolean).join(' ');
  }

  save(): void {
    if (this.saving) return;
    if (!this.form.noun) { this.error = 'Noun is required.'; return; }
    this.saving = true;
    this.error = '';
    this.service.saveClass(this.form).subscribe({
      next: saved => {
        this.saving = false;
        this.dialogOpen = false;
        this.rows = [...this.rows.filter(r => r.id !== saved.id), saved]
          .sort((a, b) => a.class_code.localeCompare(b.class_code));
        this.notify.success('Class saved', `${saved.class_code} – ${saved.class_name}`);
      },
      error: err => { this.saving = false; this.error = this.errors.handle(err, 'Save Failed'); },
    });
  }

  private loadLists(): void {
    if (this.listsLoaded) return;
    this.listsLoaded = true;
    const failed = (err: unknown) => { this.listsLoaded = false; this.errors.handle(err, 'Load Failed'); };
    this.api.getAll<{ id: number; noun_name: string }>('noun-master-1').subscribe({
      next: rows => this.nouns = [...rows].sort((a, b) => a.noun_name.localeCompare(b.noun_name)), error: failed,
    });
    this.api.getAll<{ id: number; modifier_name: string }>('modifier-master-1').subscribe({
      // "---" stands for "no modifier" in the master: here the box is left empty instead
      next: rows => this.modifiers = rows.filter(m => /[A-Za-z0-9]/.test(m.modifier_name)).sort((a, b) => a.modifier_name.localeCompare(b.modifier_name)), error: failed,
    });
  }
}
