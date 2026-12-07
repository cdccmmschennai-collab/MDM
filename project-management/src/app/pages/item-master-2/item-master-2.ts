import { Component, DoCheck, OnDestroy } from '@angular/core';
import { HttpParams } from '@angular/common/http';
import { Subscription, catchError, concatMap, forkJoin, from, map, of, takeWhile } from 'rxjs';
import { ProgressSpinner } from 'primeng/progressspinner';
import { TabsModule } from 'primeng/tabs';
import { ToggleSwitchModule } from 'primeng/toggleswitch';
import { SharedModule } from '../../shared/shared-module';
import { ItemMaster } from '../item-master/item-master';

type Tone = 'ok' | 'warn' | 'muted' | 'error';
type TextKey = 'po_text' | 'basic_text' | 'inspection_text' | 'internal_comments';

interface ValidationCheck {
  /** set for checks whose status is shown live (re-evaluated as the user edits), e.g. 'po_text' */
  key?: string;
  label: string;
  status: string;
  tone: Tone;
}

/** Part number verification states (server statuses + client-side QUEUED / PROCESSING). */
type MpnStatus = 'VERIFIED' | 'PARTIAL' | 'REVIEW' | 'UNVERIFIED' | 'INVALID' | 'QUOTA_EXCEEDED'
  | 'DISABLED' | 'QUEUED' | 'PROCESSING';

interface MpnAttribute {
  attribute_id: number;
  attribute_name: string;
  extracted_value: string;
  value_id: number | null;
  value_text: string;
  value_abbreviation?: string;
  source_url: string;
  source_type: string;
  datasource_id: number | null;
  status: 'VERIFIED' | 'NO_VALUE_MATCH' | 'REVIEW';
}

/** Attributes "Verify" column: result of POST attribute-verify/ for one row (library/services/attribute_verifier.py). */
interface AttrVerify {
  /** valid = on the page; invalid = a page was read and the value is not on it (Mismatched);
   *  unchecked = no readable source / check failed (Need to be verify) */
  state: 'valid' | 'invalid' | 'unchecked';
  reason: string;
  source_url?: string;
  snippet?: string;
  /** row signature the result was produced for; an edited row never shows a stale result */
  forKey: string;
}

/** One Class (Noun + Modifier 1-3 combination) from GET class-dropdown/ (library/services/class_master.py). */
interface ClassOption {
  id: number;
  class_name: string;
  noun_id: number;
  modifier1_id: number | null;
  modifier2_id: number | null;
  modifier3_id: number | null;
  noun__noun_name: string;
  modifier1__modifier_name: string | null;
  modifier2__modifier_name: string | null;
  modifier3__modifier_name: string | null;
}

/** Short description (and optional image) of a Class, matched on its Noun + Modifier 1 names. */
interface ClassInfo {
  noun: string;
  modifier1: string;
  title: string;
  description: string;
  /** optional image in public/images (served at /images/...), shown next to Material Code */
  image?: string;
}

/** One file of the Attachment tab (GET/POST item-master-attachments/, library/views.py). */
interface ItemAttachment {
  id: number;
  /** saved enriched item, when the file was added after Save (null before) */
  ItemMaster: number | null;
  /** Material Code the file belongs to */
  item_code: string | null;
  file_name: string;
  file_type: string;
  file_size: number | null;
  created_date: string;
  created_by_username: string | null;
}

/** Result of POST mpn-verify/ for one manufacturer row (see library/services/mpn_verifier.py). */
interface MpnResult {
  status: MpnStatus;
  message?: string;
  cached?: boolean;
  mpn?: string;
  manufacturer_name?: string;
  manufacturer_code?: string;
  product_name?: string;
  product_category?: string;
  manufacturer_match?: boolean;
  source_url?: string;
  source_type?: string;
  evidence_snippet?: string;
  mismatch_notes?: string;
  verified_at?: string;
  sources?: any[];
  specs?: any[];
  attributes?: MpnAttribute[];
  suggestions?: any[];
  mandatory_total?: number;
  mandatory_found?: number;
  mandatory_missing?: string[];
  extracted_count?: number;
  unverified_count?: number;
  /** false = part number validation only (backend MPN_FILL_ATTRIBUTES); attributes are never filled */
  attributes_enabled?: boolean;
  /** what the result was produced for, so an edited row never shows a stale result */
  forKey?: string;
}

/**
 * Material Enrichment Update (route item-master-2). Same data logic as Material Enrichment (inherited
 * unchanged: loading, cascading dropdowns, value search, manufacturer rows, saveEnrichedData).
 * This class only adds display helpers; status, validation and history are derived on the client.
 */
@Component({
  selector: 'app-item-master-2',
  imports: [SharedModule, ProgressSpinner, TabsModule, ToggleSwitchModule],
  templateUrl: './item-master-2.html',
  styleUrl: './item-master-2.scss',
})
export class ItemMaster2 extends ItemMaster implements DoCheck, OnDestroy {
  /** Same placeholder list as the backend reports (library/report.py PLACEHOLDER_VALUES). */
  private static readonly PLACEHOLDERS = new Set(['---', 'NA', 'N/A', 'TBD', '.', '0', 'NIL', 'UNKNOWN']);
  readonly TEXT_LIMIT = 4000;
  readonly NL = '\n';

  /** Right-side tabs: each shows Enriched (editable, saved) above Existing (Item Source, read-only). */
  readonly textTabs: { key: TextKey; label: string }[] = [
    { key: 'po_text', label: 'PO Text' },
    { key: 'basic_text', label: 'Basic Text' },
    { key: 'inspection_text', label: 'Inspection Text' },
    { key: 'internal_comments', label: 'Internal Comments' },
  ];
  /** active right-side tab: a text section, or the Attachment tab */
  rightTab: TextKey | 'attachments' = 'po_text';
  validationChecks: ValidationCheck[] = [];
  validated = false;
  /** Collapsible right-side sections (independent; start collapsed). */
  validationOpen = false;
  mpnPanelOpen = false;

  // ---------- Class (Noun + Modifier 1-3 in one dropdown) ----------

  classList: ClassOption[] = [];
  classesLoading = false;
  /** "noun|m1|m2|m3" (empty modifier = 0) -> class id, to show the class of a manual Noun/Modifier selection */
  private classByKey = new Map<string, number>();
  /** class being applied: shown while its Modifier lists load */
  private pendingClassId: number | null = null;
  /** latest Class selection; older answers that arrive late are ignored */
  private classSeq = 0;

  /**
   * Class info: a short description, shown automatically for the selected Class.
   * Matched on Noun + Modifier 1 so every "BEARING BALL ..." class gets it, while e.g. "VALVE BALL" does not.
   * Add an entry here for more classes.
   */
  private static readonly CLASS_INFO: ClassInfo[] = [
    {
      noun: 'BEARING', modifier1: 'BALL', title: 'Ball Bearing', image: 'images/ball-bearing.jpg',
      description: 'Rolling-element bearing that uses hardened steel balls between an inner and outer race ' +
        'to carry radial and moderate axial loads with low friction; used on shafts of pumps, motors, ' +
        'fans and gearboxes.',
    },
    {
      noun: 'BREAKER', modifier1: 'CIRCUIT', title: 'Circuit Breaker', image: 'images/breaker-circuit.jpg',
      description: 'Automatically operated electrical switch that protects a circuit from overload and ' +
        'short-circuit current by interrupting the flow; resettable after tripping. Used in distribution ' +
        'boards, MCCs and control panels.',
    },
  ];

  /** Description for the Class shown in the dropdown, or null when that class has none. */
  get classInfo(): ClassInfo | null {
    const id = this.currentClassId;
    if (id === null) return null;
    const cls = this.classList.find(c => c.id === id);
    if (!cls) return null;
    const noun = (cls.noun__noun_name || '').trim().toUpperCase();
    const m1 = (cls.modifier1__modifier_name || '').trim().toUpperCase();
    return ItemMaster2.CLASS_INFO.find(i => i.noun === noun && i.modifier1 === m1) ?? null;
  }

  /** image that failed to load; its box is hidden (and the layout falls back) instead of a broken icon */
  classImageFailed: string | null = null;

  /** Image of the selected Class (shown next to Material Code), or null when it has none / failed to load. */
  get classImage(): string | null {
    const src = this.classInfo?.image;
    return src && src !== this.classImageFailed ? src : null;
  }

  override ngOnInit(): void {
    super.ngOnInit();
    this.loadClasses();
  }

  private loadClasses(): void {
    this.classesLoading = true;
    this.apiService.getAll<ClassOption>('class-dropdown').subscribe({
      next: rows => {
        this.classList = rows || [];
        this.classByKey = new Map(this.classList.map(c =>
          [this.classKey(c.noun_id, c.modifier1_id, c.modifier2_id, c.modifier3_id), c.id]));
      },
      error: err => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Load Failed'),
    }).add(() => this.classesLoading = false);
  }

  private classKey(noun: any, m1: any, m2: any, m3: any): string {
    return `${noun}|${m1 || 0}|${m2 || 0}|${m3 || 0}`;
  }

  /** Class shown in the dropdown: the one being applied, else the one matching the Noun/Modifiers on screen. */
  get currentClassId(): number | null {
    const f: any = this.formData;
    if (this.pendingClassId !== null) return this.pendingClassId;
    if (!f.noun || f.modifier1 == null || f.modifier2 == null || f.modifier3 == null) return null;
    return this.classByKey.get(this.classKey(f.noun, f.modifier1, f.modifier2, f.modifier3)) ?? null;
  }

  /** Class picked (or cleared) by the user. */
  onClassChange(classId: number | null): void {
    const cls = this.classList.find(c => c.id === classId);
    if (!cls) {
      this.clearClassSelection();
      return;
    }
    this.applyClass(cls);
  }

  /**
   * Fill Noun and Modifier 1-3 from the Class, then continue exactly like a manual selection:
   * the Modifier lists are loaded with the same API as the Noun/Modifier dropdowns, and
   * resetCancadingDropdowns('m3') loads the template and the materials (short description and
   * attributes follow when a material is selected, as today).
   */
  private applyClass(cls: ClassOption): void {
    const seq = ++this.classSeq;
    const f: any = this.formData;
    const m1 = cls.modifier1_id ?? 0, m2 = cls.modifier2_id ?? 0, m3 = cls.modifier3_id ?? 0;
    this.pendingClassId = cls.id;

    f.noun = cls.noun_id;
    f.modifier1 = null; f.modifier2 = null; f.modifier3 = null;
    f.template_id = 0; f.item_code = undefined;
    this.modifierList1 = []; this.modifierList2 = []; this.modifierList3 = [];
    this.templateCodeList = []; this.itemCodeList = []; this.itemCodeCount = 0;
    this.resetAttributes();
    if (!this.nounList.some(n => n.id === cls.noun_id)) {
      this.nounList = [...this.nounList, { id: cls.noun_id, noun_name: cls.noun__noun_name } as any];
    }

    const noun = cls.noun_id as any;
    forkJoin({
      l1: this.apiService.getDropdown('cv-dropdown', 'modifier1', { noun }, true),
      l2: this.apiService.getDropdown('cv-dropdown', 'modifier2', { noun, modifier1: m1 as any }, true),
      l3: this.apiService.getDropdown('cv-dropdown', 'modifier3', { noun, modifier1: m1 as any, modifier2: m2 as any }, true),
    }).subscribe({
      next: ({ l1, l2, l3 }) => {
        if (seq !== this.classSeq) return;   // another Class was picked meanwhile
        this.modifierList1 = this.withModifier(l1.map(i => ({ id: i.modifier1_id, modifier_name: i.modifier1__modifier_name })), m1, cls.modifier1__modifier_name);
        this.modifierList2 = this.withModifier(l2.map(i => ({ id: i.modifier2_id, modifier_name: i.modifier2__modifier_name })), m2, cls.modifier2__modifier_name);
        this.modifierList3 = this.withModifier(l3.map(i => ({ id: i.modifier3_id, modifier_name: i.modifier3__modifier_name })), m3, cls.modifier3__modifier_name);
        f.modifier1 = m1; f.modifier2 = m2; f.modifier3 = m3;
        this.pendingClassId = null;
        this.resetCancadingDropdowns('m3');   // template + materials, same as choosing Modifier 3 by hand
      },
      error: err => {
        if (seq !== this.classSeq) return;
        this.pendingClassId = null;
        this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Load Failed');
      },
    });
  }

  /** The Class's modifier must be in its list: "--" (id 0) for an empty level, else its own entry. */
  private withModifier(list: any[], id: number, name: string | null): any[] {
    if (list.some(m => m.id === id)) return list;
    const entry = { id, modifier_name: id === 0 ? this.modiferNoneString : (name || '') };
    return id === 0 ? [entry, ...list] : [...list, entry];
  }

  /** Class cleared: clear Noun, Modifiers and material, like starting over. */
  private clearClassSelection(): void {
    ++this.classSeq;
    this.pendingClassId = null;
    const f: any = this.formData;
    f.noun = null; f.modifier1 = null; f.modifier2 = null; f.modifier3 = null;
    f.template_id = 0; f.item_code = undefined;
    this.modifierList1 = []; this.modifierList2 = []; this.modifierList3 = [];
    this.templateCodeList = []; this.itemCodeList = []; this.itemCodeCount = 0;
    this.resetAttributes();
  }

  // ---------- part number verification state ----------
  /** keyed by manufacturer row uuid */
  mpnResults: Record<number, MpnResult> = {};
  mpnEvidenceOpen: Record<number, boolean> = {};
  mpnHistory: Record<number, any[]> = {};
  mpnEnabled = true;
  /** attribute ids filled from a verified source and not yet changed by the user */
  aiFilled = new Set<number>();
  /** attribute ids where two part numbers gave different values: left empty for the user */
  aiConflicts = new Set<number>();
  private aiFilledValue = new Map<number, number>();
  /** "Search on Google" + Confirm (user pastes the page link), keyed by manufacturer row uuid */
  confirmOpen: Record<number, boolean> = {};
  confirmUrl: Record<number, string> = {};
  confirmError: Record<number, string> = {};
  confirmCanManual: Record<number, boolean> = {};
  confirmBusy: Record<number, boolean> = {};
  private mpnRun = 0;
  private mpnSub?: Subscription;

  // ---------- attributes ----------

  private valueText(row: any): string {
    return (row?.value_details?.item_value_description || '').trim();
  }

  isPlaceholder(row: any): boolean {
    const v = this.valueText(row);
    return !!v && ItemMaster2.PLACEHOLDERS.has(v.toUpperCase());
  }

  isFilled(row: any): boolean {
    return !!this.valueText(row) && !this.isPlaceholder(row);
  }

  /** Data Source / URL cell: only http(s) references become a clickable link (never javascript: etc.). */
  isLink(url: string | null | undefined): boolean {
    return /^https?:\/\//i.test((url || '').trim());
  }
  attrStatus(row: any): { label: string; tone: Tone } {
    if (this.isPlaceholder(row)) return { label: 'Placeholder', tone: 'warn' };
    if (this.isFilled(row)) return { label: 'Complete', tone: 'ok' };
    return row?.mandatory ? { label: 'Missing', tone: 'warn' } : { label: 'Optional', tone: 'muted' };
  }

  get mandatoryTotal(): number {
    return this.enrished_attributeForm.filter((a: any) => a.mandatory).length;
  }

  get mandatoryFilled(): number {
    return this.enrished_attributeForm.filter((a: any) => a.mandatory && this.isFilled(a)).length;
  }

  get filledTotal(): number {
    return this.enrished_attributeForm.filter(a => this.isFilled(a)).length;
  }

  get progressPct(): number {
    return this.mandatoryTotal ? Math.round((this.mandatoryFilled * 100) / this.mandatoryTotal) : 0;
  }

  // ---------- header ----------

  get hasItem(): boolean {
    return !!this.formData.item_code;
  }

  get workflowStatus(): { label: string; tone: Tone } {
    if (!this.hasItem) return { label: 'Not selected', tone: 'muted' };
    return this.enrished_id > 0 ? { label: 'In Progress', tone: 'warn' } : { label: 'New', tone: 'muted' };
  }

  get companyUomDiscipline(): string {
    return [this.txtCompanyCode, this.txtUOM, this.txtDiscipline]
      .map(v => (v || '').replace(/^;$/, '').trim())   // base class falls back to ';' for an empty company code
      .filter(Boolean)
      .join(' – ');
  }

  private get itemIndex(): number {
    return this.itemCodeList.findIndex(i => i.id === this.formData.item_code);
  }

  get canPrev(): boolean { return this.itemIndex > 0; }
  get canNext(): boolean { return this.itemCodeList.length > 0 && this.itemIndex < this.itemCodeList.length - 1; }

  prevItem(): void { this.goToItem(this.itemIndex - 1); }
  nextItem(): void { this.goToItem(this.itemIndex + 1); }

  private goToItem(index: number): void {
    const target = this.itemCodeList[index];
    if (!target) return;
    this.formData.item_code = target.id as any;
    this.clearMpn();
    this.onItemCodeChange({ value: target.id });   // existing load path
    this.resetValidation();
  }

  /**
   * Selection of the last enrichment record that was loaded (Class / Noun / Modifiers / template / material
   * and their dropdown lists), so Reset can bring it back even after the user changed the Class or Noun.
   */
  private loadedSelection: {
    noun: any; modifier1: any; modifier2: any; modifier3: any; template_id: any; item_code: any;
    nounList: any[]; modifierList1: any[]; modifierList2: any[]; modifierList3: any[];
    templateCodeList: any[]; itemCodeList: any[]; itemCodeCount: number;
  } | null = null;

  private rememberLoadedSelection(): void {
    const f: any = this.formData;
    this.loadedSelection = {
      noun: f.noun, modifier1: f.modifier1, modifier2: f.modifier2, modifier3: f.modifier3,
      template_id: f.template_id, item_code: f.item_code,
      nounList: [...this.nounList], modifierList1: [...this.modifierList1], modifierList2: [...this.modifierList2],
      modifierList3: [...this.modifierList3], templateCodeList: [...this.templateCodeList],
      itemCodeList: [...this.itemCodeList], itemCodeCount: this.itemCodeCount,
    };
  }

  /**
   * Reset (always active): works like a page refresh of the current enrichment record, without leaving the
   * page and without saving. After confirmation every unsaved change is discarded (Class / Noun / Modifier
   * changes included) and the record is reloaded through the existing load path, so attributes, sources/URLs,
   * texts and manufacturer rows return to their saved values (or the Item Source values when the item was never
   * saved). With no record loaded yet, the screen returns to its empty start state.
   * Attachments are stored on upload and are not affected.
   */
  resetEnrichment(): void {
    this.confirmationService.confirm({
      header: 'Reset',
      message: 'Discard all unsaved changes and reload the current record?',
      acceptLabel: 'Yes',
      rejectLabel: 'No',
      accept: () => {
        const snap = this.loadedSelection;
        ++this.classSeq;              // ignore Class loads still in flight
        this.pendingClassId = null;
        this.clearMpn();
        this.resetValidation();
        if (!snap?.item_code) {
          this.clearClassSelection();   // nothing loaded yet: default (empty) state
          return;
        }
        const f: any = this.formData;
        f.noun = snap.noun; f.modifier1 = snap.modifier1; f.modifier2 = snap.modifier2; f.modifier3 = snap.modifier3;
        f.template_id = snap.template_id; f.item_code = snap.item_code;
        this.nounList = [...snap.nounList];
        this.modifierList1 = [...snap.modifierList1];
        this.modifierList2 = [...snap.modifierList2];
        this.modifierList3 = [...snap.modifierList3];
        this.templateCodeList = [...snap.templateCodeList];
        this.itemCodeList = [...snap.itemCodeList];
        this.itemCodeCount = snap.itemCodeCount;
        this.onItemCodeChange({ value: snap.item_code });   // existing load path (same as Previous / Next)
      },
    });
  }

  onMaterialChange(event: any): void {
    this.clearMpn();
    this.onItemCodeChange(event);
    this.resetValidation();
  }

  /** Same as the base pick; a value the user picks is theirs, so the "AI" tag goes. */
  override onValueSelect(event: any, row: any, index: number) {
    super.onValueSelect(event, row, index);
    const id = this.attrId(row);
    this.aiFilled.delete(id);
    this.aiFilledValue.delete(id);
  }

  /** The base class reports "already enriched by user X on Y" through apiErrorMessage. */
  get historyNote(): string | null {
    const msg = this.apiErrorMessage || '';
    return msg.startsWith('This item is already enriched') ? msg : null;
  }

  /** Errors only (the enrichment note is shown under History, not as an error). */
  get errorNote(): string | null {
    return this.apiErrorMessage && !this.historyNote ? this.apiErrorMessage : null;
  }

  // ---------- actions ----------

  saveDraft(): void {
    this.isComplete = false;
    this.saveEnrichedData();
    this.resetValidation();
  }

  submitToQC(): void {
    this.validate();
    if (this.validationChecks.some(c => c.tone === 'error')) {
      this.notify.error('Validation failed', 'Fix the failed checks before submitting to QC.');
      return;
    }
    this.isComplete = true;
    this.saveEnrichedData();
    this.resetValidation();
  }

  validate(): void {
    const attrs = this.enrished_attributeForm as any[];
    const missing = attrs.filter(a => a.mandatory && !this.isFilled(a)).length;
    const placeholders = attrs.filter(a => this.isPlaceholder(a)).length;
    const unsourced = attrs.filter(a => this.isFilled(a) && !a.datasource && !(a.dataURL || '').trim()).length;

    this.validationChecks = [
      // count over ALL attributes (mandatory + optional); a missing mandatory value still fails the check
      { label: 'Attribute filled',
        ...(missing ? this.fail(`${this.filledTotal}/${attrs.length} (${missing} mandatory missing)`)
                    : this.pass(`${this.filledTotal}/${attrs.length}`)) },
      { label: 'No placeholder values', ...(placeholders ? this.fail(`${placeholders} found`) : this.pass()) },
      { label: 'Values have a source reference',
        ...(unsourced ? this.warn(`${unsourced} without source`) : this.pass()) },
      { key: 'po_text', label: 'PO text present', ...this.poTextCheck },
    ];
    this.validated = true;
    this.validationOpen = true;   // show the results the user just asked for (Validate / Run checks / Submit to QC)
  }

  /** Enriched PO text as loaded for the material (saved enriched text, else the Item Source text). */
  private poTextOriginal = '';

  private normText(text: string | null | undefined): string {
    return (text || '').replace(/\r\n?/g, '\n').trim();
  }

  /** PO text: Empty (warn) / Not Edited (unchanged since load) / Edited (changed by the user). Never blocks. */
  get poTextCheck(): { status: string; tone: Tone } {
    const po = this.normText(this.enrichedText('po_text'));
    if (!po) return this.warn('Empty');
    return po === this.poTextOriginal ? { status: 'Not Edited', tone: 'muted' } : { status: 'Edited', tone: 'ok' };
  }

  /** A check as displayed: live checks (PO text) follow the user's edits without re-running validation. */
  checkView(c: ValidationCheck): { status: string; tone: Tone } {
    return c.key === 'po_text' ? this.poTextCheck : c;
  }

  private pass(status = 'Passed') { return { status, tone: 'ok' as Tone }; }
  private warn(status: string) { return { status, tone: 'warn' as Tone }; }
  private fail(status: string) { return { status, tone: 'error' as Tone }; }

  private resetValidation(): void {
    this.validationChecks = [];
    this.validated = false;
  }

  // ---------- free text ----------

  /** Enriched text: the copy that saveEnrichedData() saves. */
  enrichedText(key: TextKey): string {
    return (this.enrshed_item_source as any)?.[key] || '';
  }

  setEnrichedText(key: TextKey, value: string): void {
    if (this.enrshed_item_source) (this.enrshed_item_source as any)[key] = value;
  }

  /** Existing text: the Item Source record as loaded; only read, never written. */
  existingText(key: TextKey): string {
    return (this.source_item_source as any)?.[key] || '';
  }

  textLength(value: string | null | undefined): number {
    return (value || '').length;
  }

  /** "Compare with existing" switch, one per tab (tabs are independent). */
  compareMode: Record<TextKey, boolean> = {
    po_text: false, basic_text: false, inspection_text: false, internal_comments: false,
  };
  private diffCache: Partial<Record<TextKey, { enriched: string; existing: string; segs: { text: string; added: boolean }[] }>> = {};

  /** Green dot on a tab: its enriched text has content. */
  hasText(key: TextKey): boolean {
    return !!this.enrichedText(key).trim();
  }


  /** "Copy existing to enriched" popup: shows the existing text of one tab. */
  existingDialogOpen = false;
  existingDialogKey: TextKey | null = null;

  get existingDialogLabel(): string {
    return this.textTabs.find(t => t.key === this.existingDialogKey)?.label || '';
  }

  openExisting(key: TextKey): void {
    if (!this.hasItem) return;
    this.existingDialogKey = key;
    this.existingDialogOpen = true;
  }

  /** Copy the existing text into the enriched text (stays editable; saved by Save Draft / Submit).
   *  The popup is the confirmation: it warns when this replaces different enriched text. */
  copyExisting(key: TextKey): void {
    if (!this.hasItem) return;
    this.setEnrichedText(key, this.existingText(key).slice(0, this.TEXT_LIMIT));
    this.existingDialogOpen = false;
  }

  /**
   * Enriched text split into lines, each marked "added" when the line is not in the existing text
   * (line-level LCS diff). Cached per tab on the two strings, so change detection does not redo it.
   */
  diffSegments(key: TextKey): { text: string; added: boolean }[] {
    const enriched = this.enrichedText(key);
    const existing = this.existingText(key);
    const hit = this.diffCache[key];
    if (hit && hit.enriched === enriched && hit.existing === existing) return hit.segs;

    const a = enriched.split('\n');
    const b = existing ? existing.split('\n') : [];
    const norm = (s: string) => s.trim();
    // LCS table (lines; 4000 chars keeps this small)
    const dp: number[][] = Array.from({ length: a.length + 1 }, () => new Array(b.length + 1).fill(0));
    for (let i = a.length - 1; i >= 0; i--) {
      for (let j = b.length - 1; j >= 0; j--) {
        dp[i][j] = norm(a[i]) === norm(b[j]) ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
      }
    }
    const segs: { text: string; added: boolean }[] = [];
    let i = 0, j = 0;
    while (i < a.length) {
      if (j < b.length && norm(a[i]) === norm(b[j])) { segs.push({ text: a[i], added: false }); i++; j++; }
      else if (j < b.length && dp[i][j + 1] >= dp[i + 1][j]) { j++; }
      else { segs.push({ text: a[i], added: !!norm(a[i]) }); i++; }
    }
    this.diffCache[key] = { enriched, existing, segs };
    return segs;
  }

  /** Keep the highlight layer aligned with the textarea while it scrolls. */
  syncScroll(textarea: HTMLTextAreaElement, backdrop: HTMLElement | null): void {
    if (backdrop) {
      backdrop.scrollTop = textarea.scrollTop;
      backdrop.scrollLeft = textarea.scrollLeft;
    }
  }

  // ---------- attachments (Attachment tab: one list per material; linked to the Material Code, no Save needed) ----------

  /** Same rules as the backend (ItemMasterAttachmentAPIView in library/views.py). */
  readonly ATTACH_EXTENSIONS = ['.pdf', '.doc', '.docx', '.xls', '.xlsx', '.xlsm', '.csv',
    '.png', '.jpg', '.jpeg', '.gif', '.bmp', '.webp', '.tif', '.tiff'];
  readonly ATTACH_ACCEPT = this.ATTACH_EXTENSIONS.join(',');
  readonly ATTACH_MAX_BYTES = 25 * 1024 * 1024;

  attachments: ItemAttachment[] = [];
  /** Material Code the list belongs to; a list for another material is never shown */
  private attachmentsFor = '';
  attachmentsLoading = false;
  /** files still uploading */
  uploading = 0;

  /** Material Code of the selected item ('' when none). */
  private get attachItemCode(): string {
    return this.hasItem ? String(this.formData.item_code ?? '').trim() : '';
  }

  /** Files can be attached as soon as a material is selected (no Save needed), with Edit permission. */
  get canAttach(): boolean {
    return !!this.attachItemCode && this.perm.edit;
  }

  /** Files of the current material (empty while another material's list would still be showing). */
  get itemAttachments(): ItemAttachment[] {
    const code = this.attachItemCode;
    return !code || this.attachmentsFor !== code ? [] : this.attachments;
  }

  private loadAttachments(): void {
    const id = this.attachItemCode;
    this.attachments = [];
    this.attachmentsFor = id;
    if (!id) return;
    this.attachmentsLoading = true;
    this.apiService.findSingle<ItemAttachment[]>('item-master-attachments', new HttpParams().set('item_code', id))
      .subscribe({
        next: rows => { if (this.attachmentsFor === id) this.attachments = rows || []; },
        error: err => this.notify.error('Attachments', this.attachError(err, 'Could not load attachments.')),
      }).add(() => { if (this.attachmentsFor === id) this.attachmentsLoading = false; });
  }

  /** the upload area is highlighted while files are dragged over it */
  dragOver = false;

  /** File picker change. */
  onPickFiles(input: HTMLInputElement): void {
    const files = Array.from(input.files || []);
    input.value = '';   // allow picking the same file again
    this.onAttachFiles(files);
  }

  onDragOver(event: DragEvent): void {
    event.preventDefault();   // allow dropping
    if (event.dataTransfer) event.dataTransfer.dropEffect = this.canAttach && !this.uploading ? 'copy' : 'none';
    this.dragOver = this.canAttach && !this.uploading;
  }

  onDropFiles(event: DragEvent): void {
    event.preventDefault();   // stop the browser from opening the file
    this.dragOver = false;
    if (this.uploading) return;
    this.onAttachFiles(Array.from(event.dataTransfer?.files || []));
  }

  /** Check each file, then upload them one by one. */
  private onAttachFiles(files: File[]): void {
    if (!files.length || !this.canAttach) return;
    const id = this.attachItemCode;
    const enrichedId = this.enrished_id || 0;

    const valid = files.filter(f => {
      const ext = f.name.includes('.') ? f.name.slice(f.name.lastIndexOf('.')).toLowerCase() : '';
      if (!this.ATTACH_EXTENSIONS.includes(ext)) {
        this.notify.error('File type not allowed', `${f.name}: use PDF, Word, Excel/CSV or an image.`);
        return false;
      }
      if (f.size === 0 || f.size > this.ATTACH_MAX_BYTES) {
        this.notify.error('File size', `${f.name}: ${f.size === 0 ? 'the file is empty' : 'larger than 25 MB'}.`);
        return false;
      }
      return true;
    });
    if (!valid.length) return;

    this.uploading += valid.length;
    from(valid).pipe(
      concatMap(file => {
        const fd = new FormData();
        fd.append('item_code', id);
        if (enrichedId > 0) fd.append('item_master', String(enrichedId));   // also link the saved enriched item
        fd.append('file', file, file.name);
        return this.apiService.uploadForm<ItemAttachment>('item-master-attachments', fd).pipe(
          map(row => ({ file, row, err: null as any })),
          catchError(err => of({ file, row: null as ItemAttachment | null, err })),
        );
      }),
    ).subscribe(({ file, row, err }) => {
      this.uploading = Math.max(0, this.uploading - 1);
      if (row && this.attachmentsFor === id) this.attachments = [...this.attachments, row];
      if (err) this.notify.error('Upload failed', `${file.name}: ${this.attachError(err, 'upload failed.')}`);
    });
  }

  downloadAttachment(a: ItemAttachment): void {
    this.apiService.downloadBlob(`item-master-attachments/${a.id}/download`).subscribe({
      next: blob => {
        const url = URL.createObjectURL(blob);
        const link = document.createElement('a');
        link.href = url;
        link.download = a.file_name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
      },
      error: () => this.notify.error('Download failed', `${a.file_name} could not be downloaded.`),
    });
  }

  confirmRemoveAttachment(a: ItemAttachment): void {
    if (!this.canAttach) return;
    this.confirmationService.confirm({
      message: `Delete attachment "${a.file_name}"?`,
      acceptLabel: 'Yes',
      rejectLabel: 'No',
      accept: () => this.apiService.delete('item-master-attachments', a.id).subscribe({
        next: () => { this.attachments = this.attachments.filter(x => x.id !== a.id); },
        error: err => this.notify.error('Delete failed', this.attachError(err, 'Could not delete the attachment.')),
      }),
    });
  }

  attachIcon(a: ItemAttachment): string {
    const t = (a.file_type || '').toLowerCase();
    if (t === 'pdf') return 'pi-file-pdf';
    if (['xls', 'xlsx', 'xlsm', 'csv'].includes(t)) return 'pi-file-excel';
    if (['doc', 'docx'].includes(t)) return 'pi-file-word';
    if (['png', 'jpg', 'jpeg', 'gif', 'bmp', 'webp', 'tif', 'tiff'].includes(t)) return 'pi-image';
    return 'pi-file';
  }

  fileSize(bytes: number | null | undefined): string {
    const b = bytes || 0;
    if (b < 1024) return `${b} B`;
    if (b < 1024 * 1024) return `${(b / 1024).toFixed(0)} KB`;
    return `${(b / 1024 / 1024).toFixed(1)} MB`;
  }

  private attachError(err: any, fallback: string): string {
    return err?.error?.error || err?.error?.detail || fallback;
  }

  // ---------- attribute data source ----------

  /** Data sources (Data Source master, matched on name, case ignored) whose rows show the URL input. */
  private static readonly URL_SOURCES = new Set(['WEB SOURCE', 'THIRD PARTY WEBSITE']);

  /**
   * URL input of an attribute row: shown only for Web Source / Third Party Website. Hiding it never clears
   * row.dataURL, so the URL is kept (and saved) and reappears when one of those sources is picked again.
   */
  showSourceUrl(row: any): boolean {
    if (!row?.datasource) return false;
    const src = this.dataSourceList.find((d: any) => d.id === row.datasource) as any;
    return !!src && ItemMaster2.URL_SOURCES.has(String(src.dataSource_value || '').trim().toUpperCase());
  }

  /** attribute rows whose URL section is expanded (> / ⌄ toggle); collapsed by default */
  private sourceUrlOpen = new WeakSet<object>();

  isSourceUrlOpen(row: any): boolean {
    return !!row && this.sourceUrlOpen.has(row);
  }

  toggleSourceUrl(row: any): void {
    if (!row) return;
    if (this.sourceUrlOpen.has(row)) this.sourceUrlOpen.delete(row);
    else this.sourceUrlOpen.add(row);
  }

  // ---------- attribute Verify column (value checked against the actual source page content) ----------

  /** results by attribute id */
  attrVerify: Record<number, AttrVerify> = {};
  private verifyTimer: ReturnType<typeof setTimeout> | null = null;
  private verifySubs = new Set<Subscription>();
  /** rows being checked now (attribute id -> signature), never sent twice */
  private verifyInFlight = new Map<number, string>();
  /** combined signature of all rows at the last scheduling, to notice any change */
  private verifyAllSig = '';
  private static readonly VERIFY_DEBOUNCE_MS = 800;

  /** URL the row is checked against: only the visible one (Web Source / Third Party Website). */
  private verifyUrl(row: any): string {
    return this.showSourceUrl(row) ? String(row?.dataURL || '').trim() : '';
  }

  /** Manufacturer references, including whether their part number is verified (its sources are then used). */
  private get verifyMfrSig(): string {
    return this.enrished_manufacturer_reference.map(r => {
      const st = this.mpnResult(r)?.status;
      return `${this.mpnKey(r)}:${st === 'VERIFIED' || st === 'PARTIAL' ? st : '-'}`;
    }).join(';');
  }

  /** Everything the row's check depends on: material, value, its source URL, the manufacturer references. */
  private verifySig(row: any, mfrSig: string): string {
    return [this.formData.item_code, this.valueText(row), row?.value_details?.item_value_abbreviation || '',
      this.verifyUrl(row), mfrSig].join('\u0001');
  }

  /** Result for the row's current value / source, or null while it is being (re)checked. */
  verifyResult(row: any): AttrVerify | null {
    const r = this.attrVerify[this.attrId(row)];
    return r && r.forKey === this.verifySig(row, this.verifyMfrSig) ? r : null;
  }

  verifyTitle(r: AttrVerify): string {
    return [r.reason, r.source_url, r.snippet ? `“${r.snippet}”` : ''].filter(Boolean).join('\n');
  }

  /** Any change to a value, a source URL or the manufacturer references schedules a (debounced) re-check. */
  ngDoCheck(): void {
    if (!this.hasItem || !this.enrished_attributeForm?.length) return;
    const mfrSig = this.verifyMfrSig;
    const sig = this.enrished_attributeForm
      .map((row: any) => this.isFilled(row) ? `${this.attrId(row)}=${this.verifySig(row, mfrSig)}` : '')
      .join('\u0002');
    if (sig === this.verifyAllSig) return;
    this.verifyAllSig = sig;
    if (this.verifyTimer) clearTimeout(this.verifyTimer);
    this.verifyTimer = setTimeout(() => { this.verifyTimer = null; this.runAttrVerify(); },
      ItemMaster2.VERIFY_DEBOUNCE_MS);
  }

  ngOnDestroy(): void {
    this.resetAttrVerify();
  }

  private resetAttrVerify(): void {
    if (this.verifyTimer) clearTimeout(this.verifyTimer);
    this.verifyTimer = null;
    this.verifySubs.forEach(s => s.unsubscribe());
    this.verifySubs.clear();
    this.verifyInFlight.clear();
    this.attrVerify = {};
    this.verifyAllSig = '';
  }

  /** Check the filled rows whose result is missing or out of date. */
  private runAttrVerify(): void {
    if (!this.hasItem) return;
    const mfrSig = this.verifyMfrSig;
    const sent = this.enrished_attributeForm
      .filter((row: any) => this.isFilled(row) && !this.verifyResult(row))
      .map((row: any) => ({ row, id: this.attrId(row), sig: this.verifySig(row, mfrSig) }))
      .filter(s => this.verifyInFlight.get(s.id) !== s.sig);
    if (!sent.length) return;
    sent.forEach(s => this.verifyInFlight.set(s.id, s.sig));
    const done = () => sent.forEach(s => {
      if (this.verifyInFlight.get(s.id) === s.sig) this.verifyInFlight.delete(s.id);
    });

    const payload = {
      rows: sent.map(s => ({
        key: s.id,
        attribute_name: s.row.attribute_details?.attribute_value || '',
        value: this.valueText(s.row),
        abbreviation: s.row.value_details?.item_value_abbreviation || '',
        url: this.verifyUrl(s.row),
      })),
      manufacturers: this.enrished_manufacturer_reference
        .filter(r => this.canVerify(r))
        .map(r => ({ manufacturer_id: r.manufacturer, mpn: (r.manufacturer_part_number || '').trim() })),
    };
    const sub: Subscription = this.apiService.create<any>('attribute-verify', payload).subscribe({
      next: (res: any) => {
        done();
        const byKey = new Map<number, any>((res?.results || []).map((r: any) => [r.key, r]));
        for (const s of sent) {
          const r = byKey.get(s.id);
          this.attrVerify[s.id] = r
            ? { state: r.valid ? 'valid' : (r.checked ? 'invalid' : 'unchecked'), reason: r.reason || '',
                source_url: r.source_url || '', snippet: r.snippet || '', forKey: s.sig }
            : { state: 'unchecked', reason: 'Not checked.', forKey: s.sig };
        }
      },
      error: () => {
        done();
        for (const s of sent) {
          this.attrVerify[s.id] = { state: 'unchecked', reason: 'Verification could not be run. Change the value or source to retry.', forKey: s.sig };
        }
      },
    });
    this.verifySubs.add(sub);
    sub.add(() => this.verifySubs.delete(sub));
  }

  // ---------- manufacturer ----------

  /**
   * The Material Code column is not shown on this page, so a row's material number is always the selected
   * Material Code (the base class requires them to match before a row or the item can be saved).
   */
  override addManufacturerReference(): void {
    super.addManufacturerReference();
    const added = this.enrished_manufacturer_reference[this.enrished_manufacturer_reference.length - 1];
    if (added) added.material_number = this.formData.item_code ?? null;
  }

  override onRowSaveManufacture(record: any): void {
    if (!record.material_number) record.material_number = this.formData.item_code ?? null;
    super.onRowSaveManufacture(record);
  }

  mfrCheck(record: any): 'Valid' | 'Review' {
    const ok = record.material_number == this.formData.item_code
      && !!record.manufacturer
      && !!(record.manufacturer_part_number || '').trim();
    return ok ? 'Valid' : 'Review';
  }

  // ---------- part number verification (Gemini + source evidence, backend) ----------

  /** Base-class hook: enrichment data (attributes + manufacturer rows) has loaded. */
  protected override afterEnrichmentLoaded(): void {
    this.loadAttachments();
    this.rememberLoadedSelection();   // what Reset reloads
    this.poTextOriginal = this.normText(this.enrichedText('po_text'));   // baseline for "Edited"
    this.resetAttrVerify();
    this.clearMpn();
    this.verifyAll(false);
  }

  private mpnKey(record: any): string {
    const mpn = (record?.manufacturer_part_number || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase();
    return `${record?.manufacturer || ''}|${mpn}`;
  }

  private canVerify(record: any): boolean {
    return !!record?.manufacturer && !!(record?.manufacturer_part_number || '').trim();
  }

  /** The result for this row, only if it was produced for the row's current manufacturer + MPN. */
  mpnResult(record: any): MpnResult | null {
    const r = this.mpnResults[record?.uuid];
    return r && r.forKey === this.mpnKey(record) ? r : null;
  }

  /** Rows that have a result, for the Validation panel. */
  get mpnRows(): { record: any; result: MpnResult }[] {
    return this.enrished_manufacturer_reference
      .map(record => ({ record, result: this.mpnResult(record)! }))
      .filter(x => !!x.result);
  }

  mpnBadge(status: MpnStatus | undefined): { label: string; cls: string } {
    switch (status) {
      case 'VERIFIED': return { label: 'Verified', cls: 'mpn-verified' };
      case 'PARTIAL': return { label: 'Partially Verified', cls: 'mpn-partial' };
      case 'REVIEW': return { label: 'Review', cls: 'mpn-partial' };
      case 'INVALID': return { label: 'Invalid', cls: 'mpn-invalid' };
      case 'PROCESSING': return { label: 'Processing', cls: 'mpn-processing' };
      case 'QUEUED': return { label: 'Queued', cls: 'mpn-processing' };
      case 'QUOTA_EXCEEDED': return { label: 'Limit reached', cls: 'mpn-unverified' };
      default: return { label: 'Unverified', cls: 'mpn-unverified' };
    }
  }

  /** A source URL is shown as confirmed only for these statuses. */
  showMpnUrl(result: MpnResult | null): boolean {
    return !!result?.source_url && (result.status === 'VERIFIED' || result.status === 'PARTIAL');
  }

  get mpnBusy(): boolean {
    return Object.values(this.mpnResults).some(r => r.status === 'PROCESSING' || r.status === 'QUEUED');
  }

  private clearMpn(): void {
    this.mpnRun++;
    this.mpnSub?.unsubscribe();
    this.mpnSub = undefined;
    this.mpnResults = {};
    this.mpnEvidenceOpen = {};
    this.mpnHistory = {};
    this.confirmOpen = {};
    this.confirmUrl = {};
    this.confirmError = {};
    this.confirmCanManual = {};
    this.confirmBusy = {};
    this.aiFilled.clear();
    this.aiConflicts.clear();
    this.aiFilledValue.clear();
  }

  /**
   * Verify every row with a manufacturer and part number, ONE request at a time (Gemini free tier).
   * Cached results come back at once without a Gemini call; force=true re-checks (manual).
   */
  verifyAll(force: boolean): void {
    if (!this.mpnEnabled || !this.hasItem) return;
    const rows = this.enrished_manufacturer_reference.filter(r => this.canVerify(r));
    if (!rows.length) return;
    this.mpnSub?.unsubscribe();
    rows.forEach(r => this.mpnResults[r.uuid!] = { status: 'QUEUED', forKey: this.mpnKey(r) });
    this.runQueue(rows, force);
  }

  /** Manual re-verification of one row. */
  reverify(record: any): void {
    if (!this.canVerify(record) || this.mpnBusy) return;
    this.mpnResults[record.uuid] = { status: 'QUEUED', forKey: this.mpnKey(record) };
    delete this.mpnHistory[record.uuid];
    this.runQueue([record], true);
  }

  private runQueue(rows: any[], force: boolean): void {
    const run = this.mpnRun;
    const itemCode = this.formData.item_code;
    const templateId = this.formData.template_id;
    let stopped: MpnStatus | null = null;

    this.mpnSub = from(rows).pipe(
      concatMap(record => {
        if (run !== this.mpnRun) return of(null);
        const key = this.mpnKey(record);
        this.mpnResults[record.uuid] = { status: 'PROCESSING', forKey: key };
        const payload = {
          manufacturer_id: record.manufacturer,
          mpn: (record.manufacturer_part_number || '').trim(),
          item_code: itemCode,
          template_id: templateId,
          force,
        };
        return this.apiService.create<any>('mpn-verify', payload).pipe(
          map((res: any) => ({ record, key, res: res as MpnResult })),
          catchError(() => of({ record, key, res: { status: 'UNVERIFIED', message: 'Verification request failed.' } as MpnResult })),
        );
      }),
      takeWhile(x => !x || (x.res.status !== 'QUOTA_EXCEEDED' && x.res.status !== 'DISABLED'), true),
    ).subscribe({
      next: x => {
        if (!x || run !== this.mpnRun) return;
        if (x.res.status === 'DISABLED') {
          this.mpnEnabled = false;
          stopped = 'DISABLED';
          return;
        }
        if (x.res.status === 'QUOTA_EXCEEDED') stopped = 'QUOTA_EXCEEDED';
        this.mpnResults[x.record.uuid] = { ...x.res, forKey: x.key };
        this.applyExtracted(x.res);
      },
      complete: () => {
        if (run !== this.mpnRun) return;
        // rows still waiting when the queue stopped
        for (const [uuid, r] of Object.entries(this.mpnResults)) {
          if (r.status === 'QUEUED' || r.status === 'PROCESSING') {
            if (stopped === 'DISABLED') delete this.mpnResults[+uuid];
            else this.mpnResults[+uuid] = { ...r, status: 'QUOTA_EXCEEDED',
              message: 'Daily verification limit reached - retry later.' };
          }
        }
      },
    });
  }

  private attrId(row: any): number {
    return row?.attribute_details?.id ?? (typeof row?.attribute === 'object' ? row.attribute?.id : row?.attribute);
  }

  /**
   * Fill EMPTY attributes with values the backend confirmed on a source page and matched to the
   * Value Master. Values already present (entered, saved or from source data) are never changed.
   */
  private applyExtracted(res: MpnResult): void {
    if (!res.attributes_enabled) return;   // part number validation only
    if (res.status !== 'VERIFIED' && res.status !== 'PARTIAL') return;
    for (const a of res.attributes || []) {
      if (a.status !== 'VERIFIED' || !a.value_id) continue;
      const row: any = this.enrished_attributeForm.find(r => this.attrId(r) === a.attribute_id);
      if (!row || this.aiConflicts.has(a.attribute_id)) continue;

      if (this.aiFilled.has(a.attribute_id)) {
        // filled by another part number: same value is fine, a different value needs the user
        if (this.aiFilledValue.get(a.attribute_id) !== a.value_id) {
          row.value_id = undefined;
          row.value_details = null;
          row.valueText = '';
          row.datasource = null;
          row.dataURL = '';
          this.aiFilled.delete(a.attribute_id);
          this.aiFilledValue.delete(a.attribute_id);
          this.aiConflicts.add(a.attribute_id);
        }
        continue;
      }
      if (this.valueText(row)) continue;   // has a value: user-owned, never overwritten

      row.value_id = a.value_id;
      row.value_details = { id: a.value_id, item_value_description: a.value_text,
                            item_value_abbreviation: a.value_abbreviation };
      row.valueText = a.value_text;
      if (a.datasource_id) row.datasource = a.datasource_id;
      row.dataURL = a.source_url;
      this.aiFilled.add(a.attribute_id);
      this.aiFilledValue.set(a.attribute_id, a.value_id);
    }
  }

  isAiFilled(row: any): boolean {
    return this.aiFilled.has(this.attrId(row));
  }

  isAiConflict(row: any): boolean {
    return this.aiConflicts.has(this.attrId(row));
  }

  /** Source wording for the Validation panel. */
  sourceLabel(r: MpnResult): string {
    if (r.source_type === 'DATASHEET') return 'Manufacturer datasheet';
    if (r.source_type !== 'DISTRIBUTOR') return 'Official manufacturer website';
    const sites = new Set((r.sources || []).filter((s: any) => s.passed && s.source_type === 'DISTRIBUTOR')
      .map((s: any) => { try { return new URL(s.url).hostname.split('.').slice(-2).join('.'); } catch { return s.url; } }));
    return sites.size > 1 ? `Distributor websites (${sites.size} sites)` : 'Distributor page';
  }

  /** Normal Google search for the part number, in the user's own browser (new tab). */
  googleUrl(record: any): string {
    const mpn = (record?.manufacturer_part_number || '').trim();
    return 'https://www.google.com/search?q=' + encodeURIComponent(`"${mpn}"`);
  }

  /** Google + Confirm is offered while the part is not Verified. */
  canConfirm(record: any): boolean {
    const r = this.mpnResult(record);
    return this.canVerify(record) && (!r || (r.status !== 'VERIFIED' && r.status !== 'QUEUED' && r.status !== 'PROCESSING'));
  }

  toggleConfirm(record: any): void {
    const uuid = record.uuid;
    this.confirmOpen[uuid] = !this.confirmOpen[uuid];
    this.confirmError[uuid] = '';
    this.confirmCanManual[uuid] = false;
  }

  /** Send the pasted link; manual=true saves a manual confirmation when the server can't read the page. */
  confirmPart(record: any, manual = false): void {
    const uuid = record.uuid;
    const url = (this.confirmUrl[uuid] || '').trim();
    if (!url) { this.confirmError[uuid] = 'Paste the link of the page that shows this part number.'; return; }
    const run = this.mpnRun;
    const key = this.mpnKey(record);
    this.confirmBusy[uuid] = true;
    this.confirmError[uuid] = '';
    this.apiService.create<any>('mpn-verify/confirm', {
      manufacturer_id: record.manufacturer,
      mpn: (record.manufacturer_part_number || '').trim(),
      url,
      manual,
    }).subscribe({
      next: (res: any) => {
        this.confirmBusy[uuid] = false;
        if (run !== this.mpnRun) return;
        if (!res?.ok) {
          this.confirmError[uuid] = res?.message || 'Not confirmed.';
          this.confirmCanManual[uuid] = !!res?.can_confirm_manually;
          return;
        }
        this.mpnResults[uuid] = { ...(res as MpnResult), forKey: key };
        delete this.mpnHistory[uuid];
        this.confirmOpen[uuid] = false;
        this.confirmUrl[uuid] = '';
        this.notify.success('Part number confirmed', res.message || '');
      },
      error: () => {
        this.confirmBusy[uuid] = false;
        this.confirmError[uuid] = 'Confirmation request failed.';
      },
    });
  }

  toggleEvidence(record: any): void {
    const uuid = record.uuid;
    this.mpnEvidenceOpen[uuid] = !this.mpnEvidenceOpen[uuid];
    if (this.mpnEvidenceOpen[uuid] && !this.mpnHistory[uuid]) {
      const params = new HttpParams()
        .set('manufacturer_id', String(record.manufacturer))
        .set('mpn', (record.manufacturer_part_number || '').trim());
      this.mpnHistory[uuid] = [];
      this.apiService.findSingle<any[]>('mpn-verify/history', params).subscribe({
        next: rows => this.mpnHistory[uuid] = rows || [],
        error: () => this.mpnHistory[uuid] = [],
      });
    }
  }
}
