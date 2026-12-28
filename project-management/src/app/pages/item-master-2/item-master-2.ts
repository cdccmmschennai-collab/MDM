import { AfterViewInit, Component, DoCheck, ElementRef, HostListener, NgZone, OnDestroy, inject } from '@angular/core';
import { Location } from '@angular/common';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';
import { ActivatedRoute } from '@angular/router';
import { HttpParams } from '@angular/common/http';
import { Subscription, catchError, concatMap, forkJoin, from, map, of, takeWhile } from 'rxjs';
import { AutoComplete } from 'primeng/autocomplete';
import { ProgressSpinner } from 'primeng/progressspinner';
import { TabsModule } from 'primeng/tabs';
import { ToggleSwitchModule } from 'primeng/toggleswitch';
import { SharedModule } from '../../shared/shared-module';
import { ItemMaster } from '../item-master/item-master';
import { EditLock } from '../../services/edit-lock';

type Tone = 'ok' | 'warn' | 'muted' | 'error';
/** Row density of the Attributes table (sizes: density-* classes in the stylesheet). */
type AttrDensity = 'comfortable' | 'compact';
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
  /** verified = value and its heading found on the source (green ✓ Verified);
   *  check = value found but under a different heading, e.g. "Actual Frequency: 60" for Frequency = 60 (orange ⚠ Check);
   *  review = value not found on the source, no readable source, or the check failed (yellowish-orange ! Review) */
  state: 'verified' | 'check' | 'review';
  reason: string;
  source_url?: string;
  snippet?: string;
  /** row signature the result was produced for; an edited row never shows a stale result */
  forKey: string;
}

/** One specification found by Google for the exact part number (library/services/mpn_google_check.py). */
interface GoogleSpec {
  section: 'ELECTRICAL' | 'MECHANICAL' | 'TECHNICAL' | 'GENERAL';
  name: string;
  value: string;
  unit: string;
  source_url: string;
  source_type: string;
  /** Google read the page; false = seen in the search results only */
  page_read: boolean;
  /** the class attribute it belongs to (null: the class has none) and its Value Master row (null: none) */
  attribute_id: number | null;
  attribute_name: string;
  value_id: number | null;
  value_text: string;
  value_abbreviation: string;
  datasource_id: number | null;
  status: 'MATCHED' | 'NO_VALUE_MATCH' | 'NO_ATTRIBUTE' | 'REVIEW' | 'DUPLICATE';
  /** ticked: Save fills the attribute */
  selected?: boolean;
}

/** Result of POST mpn-verify/google/: part number + manufacturer check, and the part's specifications. */
interface GoogleCheck {
  status: 'VERIFIED' | 'PART_MISMATCH' | 'MFR_MISMATCH' | 'NOT_FOUND' | 'ERROR' | 'DISABLED' | 'QUOTA_EXCEEDED';
  /** the Google API itself; says nothing about the part number */
  api_status: 'CONNECTED' | 'ERROR' | 'QUOTA_EXCEEDED';
  /** Google's own error text */
  api_detail: string;
  message: string;
  query: string;
  manufacturer_name: string;
  part_ok: boolean;
  manufacturer_ok: boolean;
  source_website: string;
  source_url: string;
  source_type: string;
  specifications: GoogleSpec[];
  /** class attributes nothing was found for */
  not_found: string[];
  /** false: for review only (the product contradicts the material) */
  can_fill: boolean;
  mismatch_notes: string;
  /** Google's Search Suggestions (HTML), to be shown with the result */
  suggestions: string;
}

/** Google search of one manufacturer row, shown in the Part Number Verification container. */
interface GoogleSearch {
  /** manufacturer + part number searched: an edited row never shows a stale result */
  forKey: string;
  busy: boolean;
  error: string;
  result: GoogleCheck | null;
  sections: { title: string; specs: GoogleSpec[] }[];
  suggestions: SafeHtml | null;
  sub?: Subscription;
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

/** One file of the attachment popup (GET/POST item-master-attachments/, library/views.py). */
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
  providers: [EditLock],   // one per open copy of this page
})
export class ItemMaster2 extends ItemMaster implements AfterViewInit, DoCheck, OnDestroy {
  /** Same placeholder list as the backend reports (library/report.py PLACEHOLDER_VALUES). */
  private static readonly PLACEHOLDERS = new Set(['---', 'NA', 'N/A', 'TBD', '.', '0', 'NIL', 'UNKNOWN']);
  readonly TEXT_LIMIT = 4000;
  /** same as the database column (ItemSource.short_desc) */
  readonly SHORT_DESC_LIMIT = 40;
  readonly NL = '\n';

  /** Right-side tabs: each shows Enriched (editable, saved) above Existing (Item Source, read-only). */
  readonly textTabs: { key: TextKey; label: string }[] = [
    { key: 'po_text', label: 'PO Text' },
    { key: 'basic_text', label: 'Basic Text' },
    { key: 'inspection_text', label: 'Inspection Text' },
    { key: 'internal_comments', label: 'Internal Comments' },
  ];
  /** active right-side tab: a text section */
  rightTab: TextKey = 'po_text';
  /** Attributes table: Compact by default, button for Comfortable (same as Client Source Data) */
  attrDensity: AttrDensity = 'compact';

  // ---------- Compact: all attributes on one screen ----------

  /** Compact row height in px: the usual one (--at-row in the stylesheet) and the smallest still readable (9px text) */
  private static readonly ROW_MAX = 33;
  private static readonly ROW_MIN = 14;
  private readonly zone = inject(NgZone);
  private fitObserver: ResizeObserver | null = null;
  /** sizes set by fitCompact(), removed again for Comfortable */
  private fitVars: string[] = [];

  /** Start the fit-to-screen of the default Compact mode once the table is on the page. */
  ngAfterViewInit(): void {
    this.setAttrDensity(this.attrDensity);
  }

  setAttrDensity(key: AttrDensity): void {
    this.attrDensity = key;
    this.stopFit();
    if (key !== 'compact') return;
    const scroller = this.host.closest('.layout-right');
    const card = this.host.querySelector<HTMLElement>('.im2-attributes');
    const table = card?.querySelector<HTMLElement>('.im2-attr-table');
    if (!scroller || !card || !table) return;
    // refit when the screen, the rows or anything above the table changes size (also runs once at the start)
    this.zone.runOutsideAngular(() => {
      this.fitObserver = new ResizeObserver(() => this.fitCompact(scroller, card, table));
      [scroller, card, table, ...this.host.querySelectorAll('.im2, .im2-header, .im2-fields')]
        .forEach(el => this.fitObserver!.observe(el));
    });
  }

  private stopFit(): void {
    this.fitObserver?.disconnect();
    this.fitObserver = null;
    const card = this.host.querySelector<HTMLElement>('.im2-attributes');
    this.fitVars.forEach(name => card?.style.removeProperty(name));
    this.fitVars = [];
  }

  /** Largest row height with which the Attributes card ends inside the screen (page at its top). */
  private fitCompact(scroller: Element, card: HTMLElement, table: HTMLElement): void {
    if (!card.offsetHeight) return;   // page is in a hidden tab
    const scrollTop = scroller.scrollTop;
    const limit = scroller.getBoundingClientRect().top + scroller.clientHeight
      - parseFloat(getComputedStyle(card).paddingBottom) - 1;
    const fits = (row: number) => {
      this.setCompactRow(card, row);
      return table.getBoundingClientRect().bottom + scroller.scrollTop <= limit;   // real height: wrapped text counts
    };
    if (!fits(ItemMaster2.ROW_MAX)) {
      let low = ItemMaster2.ROW_MIN, high = ItemMaster2.ROW_MAX;
      while (high - low > 0.25) {
        const mid = (low + high) / 2;
        if (fits(mid)) low = mid; else high = mid;
      }
      this.setCompactRow(card, low);
    }
    if (scroller.scrollTop !== scrollTop) scroller.scrollTop = scrollTop;   // moved while the table was shorter
  }

  /** Everything in a row scales with its height; at ROW_MAX these are the stylesheet's own sizes. */
  private setCompactRow(card: HTMLElement, row: number): void {
    const t = (row - ItemMaster2.ROW_MIN) / (ItemMaster2.ROW_MAX - ItemMaster2.ROW_MIN);   // 0 smallest … 1 usual
    const padY = 5 * t;
    const control = row - 1 - 2 * padY;   // 1px border
    const px: Record<string, number> = {
      '--at-row': row,
      '--at-pad-y': padY,
      '--at-control': control,
      '--at-font': 9 + 3 * t,
      '--at-source-line': Math.min(16, control - 2),
      '--at-head-pad': 2 + 5 * t,
      '--at-badge-font': 8 + 2.5 * t,
      '--at-badge-line': Math.min(14, control - 4),
      '--at-icon': 8 + 3 * t,
      '--at-gap': 1 + t,
    };
    Object.entries(px).forEach(([name, value]) => card.style.setProperty(name, `${value}px`));
    card.style.setProperty('--at-badge-pad', `${t}px ${3 + 3 * t}px`);
    this.fitVars = [...Object.keys(px), '--at-badge-pad'];
  }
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

  // ---------- open another material in a new header tab of the app (this screen and its unsaved changes stay) ----------

  private readonly route = inject(ActivatedRoute);
  private readonly location = inject(Location);

  /** material asked for by the URL of a tab opened with openMaterialInTab(); applied once the lists load */
  private pendingDeepLink: { item: string; noun: number; m1: number; m2: number; m3: number } | null = null;

  /** ?item=&noun=&m1=&m2=&m3= -> pendingDeepLink; the query string is then removed from the address bar */
  private readDeepLink(): void {
    const q = this.route.snapshot.queryParamMap;
    const item = (q.get('item') || '').trim();
    const noun = Number(q.get('noun'));
    if (!item || !noun) return;
    this.pendingDeepLink = { item, noun, m1: Number(q.get('m1')) || 0, m2: Number(q.get('m2')) || 0, m3: Number(q.get('m3')) || 0 };
    this.location.replaceState(this.location.path().split('?')[0]);   // same tab path, without ?item=...
  }

  /** Class list loaded: select the deep-linked material's Class (loads Modifiers, template and Material Codes). */
  private applyDeepLinkClass(): void {
    const link = this.pendingDeepLink;
    if (!link) return;
    const id = this.classByKey.get(this.classKey(link.noun, link.m1, link.m2, link.m3));
    const cls = this.classList.find(c => c.id === id);
    if (!cls) {
      this.pendingDeepLink = null;
      this.notify.error('Material not found', `The class of material ${link.item} is not available.`);
      return;
    }
    this.applyClass(cls);
  }

  /** Material Code list of the deep-linked Class loaded: open the material (same load path as Previous / Next). */
  private applyDeepLinkItem(): void {
    const link = this.pendingDeepLink;
    if (!link || this.pendingClassId !== null || !this.itemCodeList.length) return;
    this.pendingDeepLink = null;
    if (!this.itemCodeList.some(i => String(i.id) === link.item)) {
      this.notify.error('Material not found', `Material ${link.item} is not in the list of its class.`);
      return;
    }
    this.goToItem(this.itemCodeList.findIndex(i => String(i.id) === link.item));
  }

  // Material Code ↗ / Ctrl+click: openMaterialInTab() and onMaterialOptionClick() come from ItemMaster
  // (shared with the Material Enrichment page).

  // ---------- browser refresh: each Material Enrichment Update tab keeps its own state ----------
  // A browser refresh reloads the whole app. So that refreshing one tab ("Material Enrichment Update 2") does not
  // wipe the others, every copy saves ITS OWN state in this browser tab's sessionStorage, under its own tab path,
  // when the page unloads:
  //  - the tab on screen (the one refreshed): only its material, which is then reloaded fresh from the server;
  //  - every other copy: its material AND its unsaved edits, restored when that tab is opened again.
  // Nothing is shared between copies; closing a tab (or logging out) deletes its saved state.

  private static readonly STATE_PREFIX = 'im2-tab-state:';
  /** URL path of this copy ('/item-master-2' or '/item-master-2/<id>'): the key of its saved state */
  private tabPath = '';
  /** unsaved edits to put back once the restored material has loaded */
  private pendingEdits: { item: string; attributes: any[]; texts: Record<string, any>; manufacturers: any[] } | null = null;

  private get stateKey(): string {
    return ItemMaster2.STATE_PREFIX + this.tabPath;
  }

  @HostListener('window:pagehide')
  saveTabState(): void {
    try {
      const f: any = this.formData;
      if (!this.tabPath || !f?.item_code || !f.noun) {
        sessionStorage.removeItem(this.stateKey);
        return;
      }
      const onScreen = this.location.path().split('?')[0] === this.tabPath;
      const state: any = {
        item: String(f.item_code), noun: f.noun, m1: f.modifier1 ?? 0, m2: f.modifier2 ?? 0, m3: f.modifier3 ?? 0,
      };
      if (!onScreen) {   // a tab in the background keeps its unsaved edits; the refreshed one reloads fresh
        const src: any = this.enrshed_item_source || {};
        state.edits = {
          attributes: this.enrished_attributeForm,
          texts: { basic_text: src.basic_text, internal_comments: src.internal_comments,
                   inspection_text: src.inspection_text, po_text: src.po_text },
          manufacturers: this.enrished_manufacturer_reference,
        };
      }
      sessionStorage.setItem(this.stateKey, JSON.stringify(state));
    } catch { /* storage full / blocked: the tab simply starts empty after a refresh */ }
  }

  /** After a browser refresh: reopen this copy's material (and its unsaved edits) from its saved state. */
  private readTabState(): void {
    if (this.pendingDeepLink) return;   // opened for a material (↗): that material wins
    try {
      const raw = sessionStorage.getItem(this.stateKey);
      if (!raw) return;
      const st = JSON.parse(raw);
      if (!st?.item || !st.noun) return;
      this.pendingDeepLink = { item: String(st.item), noun: Number(st.noun),
        m1: Number(st.m1) || 0, m2: Number(st.m2) || 0, m3: Number(st.m3) || 0 };
      if (st.edits) {
        this.pendingEdits = { item: String(st.item), attributes: st.edits.attributes || [],
          texts: st.edits.texts || {}, manufacturers: st.edits.manufacturers || [] };
      }
    } catch { /* unreadable: start empty */ }
  }

  /** The restored material has loaded from the server: put this tab's unsaved edits back over it. */
  private applyPendingEdits(): void {
    const edits = this.pendingEdits;
    if (!edits) return;
    this.pendingEdits = null;
    if (String(this.formData.item_code) !== edits.item) return;   // another material is on screen now
    if (edits.attributes.length) this.enrished_attributeForm = edits.attributes;
    const src: any = this.enrshed_item_source;
    if (src) {
      for (const k of ['basic_text', 'internal_comments', 'inspection_text', 'po_text']) {
        if (edits.texts[k] !== undefined) src[k] = edits.texts[k];
      }
    }
    this.enrished_manufacturer_reference = edits.manufacturers;
    // new manufacturer rows must not reuse a restored row's uuid
    this.manu_index = Math.max(0, ...edits.manufacturers.map((m: any) => Number(m?.uuid) || 0)) + 1;
    this.editLock.setCode(this.attachItemCode);
    this.editLock.begin(true);   // unsaved edits are back on screen: still editing
  }

  override ngOnInit(): void {
    super.ngOnInit();
    this.tabPath = this.location.path().split('?')[0];
    this.readDeepLink();
    this.readTabState();
    this.loadClasses();
    this.watchEditing();
  }

  // ---------- editing lock: a material can be edited in one copy of this page at a time (services/edit-lock.ts) ----------
  // Fields that edit the material are marked data-edit in the template. The first edit takes the lock; while
  // another copy has it, those fields only show the popup below. Saving, Reset, another material, closing the
  // tab or the browser gives it back. Leaving for another screen keeps it, because the unsaved edits are kept too.

  readonly editLock = inject(EditLock);
  private readonly host: HTMLElement = inject(ElementRef).nativeElement;
  /** "Code Already Being Edited" popup */
  lockDialogOpen = false;

  get lockMessage(): string {
    return this.editLock.byMe
      ? 'This material code is already being edited by you in Material Enrichment Update. ' +
        'You cannot edit the same code simultaneously in another page.'
      : `This material code is already being edited by ${this.editLock.by} in Material Enrichment Update. ` +
        'You cannot edit the same code at the same time.';
  }

  /** Call before anything that edits the material; false (and the popup) while another copy is editing it. */
  private beginEdit(): boolean {
    this.editLock.setCode(this.attachItemCode);
    const ok = this.editLock.begin();
    if (!ok) this.showLocked();
    return ok;
  }

  /** The popup, unless the other copy has just finished. */
  private showLocked(): void {
    this.editLock.recheck(() => this.lockDialogOpen = true);
  }

  private watchEditing(): void {
    // capture phase: before the field itself reacts. The listeners go away with the page's element.
    for (const type of ['pointerdown', 'mousedown', 'touchstart', 'click', 'keydown', 'beforeinput', 'paste', 'drop']) {
      this.host.addEventListener(type, e => this.guardEdit(e), { capture: true, passive: false });
    }
    // refused just as the first edit started: drop that edit. Edits made earlier are left on screen (not savable).
    this.editLock.refused.subscribe(({ started }) => {
      this.lockDialogOpen = true;
      if (!started) this.goToItem(this.itemIndex);
    });
    // the other copy finished: show what it saved
    this.editLock.freed.subscribe(({ started }) => {
      if (!started) this.goToItem(this.itemIndex);
      else this.notify.error('Material changed', 'This material was edited in another page. Use Reset to load the latest data before saving.');
    });
  }

  private guardEdit(event: Event): void {
    const target = event.target as HTMLElement;
    if (!this.hasItem || !target.closest?.('[data-edit]')) return;
    const isText = target.tagName === 'TEXTAREA';
    const key = event instanceof KeyboardEvent ? event : null;
    const isEditKey = !!key && !key.ctrlKey && !key.metaKey && !key.altKey &&
      (key.key.length === 1 || ['Enter', 'Backspace', 'Delete'].includes(key.key) ||
       (!isText && ['ArrowUp', 'ArrowDown'].includes(key.key)));

    if (!this.editLock.locked) {
      // reading a text (click, select, scroll) is not editing it; typing is
      const starts = key ? isEditKey : event.type === 'beforeinput' || event.type === 'paste' ||
        event.type === 'drop' || (event.type === 'click' && !isText);
      if (starts) this.beginEdit();
      return;
    }

    // view-only: a text can still be selected, copied and scrolled (it is read-only)
    const area = target as HTMLTextAreaElement;
    if (key && !isEditKey && !(['v', 'x'].includes(key.key.toLowerCase()) && (key.ctrlKey || key.metaKey))) return;
    if (isText && ['pointerdown', 'mousedown', 'touchstart'].includes(event.type)) return;
    if (isText && event.type === 'click' && area.selectionStart !== area.selectionEnd) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!['pointerdown', 'mousedown', 'touchstart'].includes(event.type)) this.showLocked();
  }

  protected override saveExtras(): object {
    return { edit_token: this.editLock.token };
  }

  override confirmDelete(row: any, index: number, isAttribute = true): void {
    if (this.beginEdit()) super.confirmDelete(row, index, isAttribute);
  }

  private loadClasses(): void {
    this.classesLoading = true;
    this.apiService.getAll<ClassOption>('class-dropdown').subscribe({
      next: rows => {
        this.classList = rows || [];
        this.classByKey = new Map(this.classList.map(c =>
          [this.classKey(c.noun_id, c.modifier1_id, c.modifier2_id, c.modifier3_id), c.id]));
        this.applyDeepLinkClass();   // tab opened for a material: select its Class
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
    this.pendingDeepLink = null;   // the user's own choice wins over a material still being opened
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
  /** Google specification searches, keyed by manufacturer row uuid */
  private googleSearches: Record<number, GoogleSearch> = {};
  /** rows whose number / manufacturer was just entered: searched after a short pause */
  private googleTimers: Record<number, ReturnType<typeof setTimeout>> = {};
  private googleKeyBeforeEdit: Record<number, string> = {};
  private static readonly GOOGLE_DEBOUNCE_MS = 1000;
  private readonly sanitizer = inject(DomSanitizer);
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

  /** Header count "Item 12 of 240": position of the selected Material Code in the Material Code list
   *  (the list Previous / Next move through), or null when no material is selected. */
  get itemPosition(): number | null {
    const i = this.itemIndex;
    return i >= 0 ? i + 1 : null;
  }

  get canPrev(): boolean { return this.itemIndex > 0; }
  get canNext(): boolean { return this.itemCodeList.length > 0 && this.itemIndex < this.itemCodeList.length - 1; }

  prevItem(): void { this.goToItem(this.itemIndex - 1); }
  nextItem(): void { this.goToItem(this.itemIndex + 1); }

  /** Save Draft / Submit to TL: open the next material of the list, ready for its own request (same as Next).
   *  On the last material the page resets as before. */
  protected override afterRequestSaved(submitted: boolean): boolean {
    if (!this.canNext) return false;
    this.editLock.release();      // this material's edits are saved
    this.nextItem();
    return true;
  }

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
      key: 'im2Reset',   // own popup in the template: orange warning icon, orange Yes / No buttons
      header: 'Reset',
      message: 'Discard all unsaved changes and reload the current record?',
      accept: () => {
        this.editLock.release();      // edits discarded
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

  // ---------- Value dropdown: stored values of the attribute in the selected class; typing searches Value Master ----------

  /** Last list loaded from the server, and the class + attribute it belongs to. */
  private storedValues: { key: string; values: ValueModel[] } | null = null;
  private storedValuesSeq = 0;   // an older answer (other attribute / material / search text) is ignored
  private readonly valueSearchPageSize = 100;

  private storedValuesKey(row: any): string {
    return `${this.formData.template_id}|${this.attrId(row)}`;
  }

  /** Values that Material Numbers of the selected class already have for this attribute, with their count. */
  private loadStoredValues(row: any) {
    const key = this.storedValuesKey(row);
    const seq = this.storedValuesSeq;
    const params = new HttpParams().set('template_id', this.formData.template_id).set('attribute_id', this.attrId(row));
    return this.apiService.findSingle<ValueModel[]>('attribute-value-counts', params).pipe(
      map(values => {
        if (seq === this.storedValuesSeq) this.storedValues = { key, values };
        return values;
      }));
  }

  /**
   * Value dropdown (replaces the search of the base page).
   * No text: only the stored values of this attribute, loaded again on every opening so the counts are current.
   * Text: every matching record of the complete Value Master (description or abbreviation), first page; more pages
   * load on scroll (loadMoreValues). The count always means "Material Numbers of the selected class with this value
   * for this attribute", so it is 0 for a value that is not used there.
   */
  override searchValues(event: any, row: any): void {
    const query = (event.query || '').trim();
    const seq = ++this.storedValuesSeq;
    row._valueQuery = query;
    row._valueNextPage = null;   // the stored values are one complete list
    row._valueLoading = false;

    if (!this.formData.template_id) { row.filteredValues = []; return; }

    const onError = (err: any) => {
      if (seq !== this.storedValuesSeq) return;
      row.filteredValues = [];
      this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Value Search Failed');
    };

    if (!query) {
      this.loadStoredValues(row).subscribe({
        next: values => {
          if (seq !== this.storedValuesSeq) return;
          this.rememberValues(values);
          row.filteredValues = [...values];
        },
        error: onError,
      });
      return;
    }

    // the stored values give the counts; loaded here only when the user types without opening the list first
    const stored = this.storedValues?.key === this.storedValuesKey(row)
      ? of(this.storedValues.values) : this.loadStoredValues(row);
    forkJoin([stored, this.valueSearchPage(query, 1)]).subscribe({
      next: ([values, res]) => {
        if (seq !== this.storedValuesSeq) return;
        row.filteredValues = this.withCounts(res?.results, values, []);
        row._valueNextPage = res?.next ? 2 : null;
        this.rememberValues(row.filteredValues);
      },
      error: onError,
    });
  }

  /** Next page of the Value Master search when the user scrolls near the end of the list. */
  override loadMoreValues(event: any, row: any): void {
    const loaded = row.filteredValues?.length || 0;
    if (!row._valueNextPage || row._valueLoading || (event?.last ?? 0) < loaded - 10) return;

    const seq = this.storedValuesSeq;
    const page = row._valueNextPage;
    row._valueLoading = true;
    this.valueSearchPage(row._valueQuery, page).subscribe({
      next: res => {
        if (seq !== this.storedValuesSeq) return;
        const more = this.withCounts(res?.results, this.storedValues?.values || [], row.filteredValues);
        row._valueNextPage = res?.next ? page + 1 : null;
        row._valueLoading = false;
        if (more.length) {
          row.filteredValues = [...row.filteredValues, ...more];
          this.rememberValues(more);
        } else {
          this.loadMoreValues(event, row);   // only duplicates on this page: the list did not grow, go on
        }
      },
      error: err => {
        if (seq !== this.storedValuesSeq) return;
        row._valueLoading = false;
        this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Value Search Failed');
      },
    });
  }

  /** Text cleared: p-autoComplete closes its list (after delay / 2), then it opens again with the stored values. */
  onValueCleared(autoComplete: AutoComplete): void {
    ++this.storedValuesSeq;   // a search still running must not fill the list
    setTimeout(() => {
      const input = autoComplete.inputEL?.nativeElement;
      if (input && !input.value && document.activeElement === input) autoComplete.search(null, '', 'dropdown');
    }, autoComplete.delay);
  }

  private valueSearchPage(query: string, page: number) {
    return this.apiService.getAllWithPage<ValueModel>('attribute-value-search', page, this.valueSearchPageSize, query);
  }

  /**
   * Value Master records as dropdown options. Value Master holds duplicates: the same description + abbreviation is
   * one option (also when already in "shown"). A stored value is used as it is, with its count and record id.
   */
  private withCounts(records: ValueModel[] | undefined, stored: ValueModel[], shown: ValueModel[]): ValueModel[] {
    const textKey = (v: ValueModel) => JSON.stringify([v.item_value_description || '', v.item_value_abbreviation || '']);
    const storedByText = new Map(stored.map(v => [textKey(v), v]));
    const seen = new Set(shown.map(textKey));
    const options: ValueModel[] = [];
    for (const r of records || []) {
      const key = textKey(r);
      if (seen.has(key)) continue;
      seen.add(key);
      options.push(storedByText.get(key) ?? {
        id: r.id, item_value_description: r.item_value_description,
        item_value_abbreviation: r.item_value_abbreviation, material_count: 0,
      });
    }
    return options;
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
    if (!this.beginEdit()) return;
    this.isComplete = false;
    this.workflowSubmit = false;   // approval workflow: draft only
    this.saveEnrichedData();
    this.resetValidation();
  }

  submitToQC(): void {
    if (!this.beginEdit()) return;
    this.validate();
    const failed = this.validationChecks.filter(c => c.tone === 'error');
    if (failed.length) {
      if (!this.usesApproval) {
        this.notify.error('Validation failed', 'Fix the failed checks before submitting to QC.');
        return;
      }
      // Submit to TL: a warning only; the employee may still send it and the Team Leader decides
      this.confirmationService.confirm({
        key: 'im2SubmitWarn',
        header: 'Validation failed',
        message: 'These checks failed: ' + failed.map(c => `${c.label} (${c.status})`).join('; ') +
          '. Submit this material to your Team Leader anyway?',
        accept: () => this.sendSubmit(),
      });
      return;
    }
    this.sendSubmit();
  }

  /** Submit to QC / Submit to TL once the checks passed (or the warning was accepted). */
  private sendSubmit(): void {
    this.isComplete = true;
    this.workflowSubmit = true;    // approval workflow: also send to the Team Leader (ignored in 'direct' mode)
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
    if (!this.hasItem || !this.beginEdit()) return;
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

  // ---------- attachments (popup beside the heading: one list per material; linked to the Material Code, no Save needed) ----------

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
  /** Attachment popup, opened with the paperclip beside the page heading */
  attachDialogOpen = false;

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
    if (this.editLock.locked) { this.showLocked(); return; }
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
    if (this.editLock.locked) { this.showLocked(); return; }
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

  /** abbreviations kept in capitals when a Data Source label is shown in Title Case ("PV PHOTO" -> "PV Photo") */
  private static readonly SOURCE_ACRONYMS = new Set(['PV', 'OEM', 'URL', 'PDF', 'SPIR', 'MPN', 'QC', 'ID']);

  /** Data Source label for display: an ALL-CAPS name in Title Case ("WEB SOURCE" -> "Web Source");
   *  names already in mixed case ("Third Party Website") are shown as they are. */
  private dataSourceLabel(value: string): string {
    const text = String(value || '').trim();
    if (!text || text !== text.toUpperCase()) return text;
    return text.toLowerCase().replace(/[a-z0-9]+/g, w =>
      ItemMaster2.SOURCE_ACRONYMS.has(w.toUpperCase()) ? w.toUpperCase() : w.charAt(0).toUpperCase() + w.slice(1));
  }

  private sourceOptionsFor: any[] | null = null;
  private sourceOptionsCache: any[] = [];

  /** Data Source dropdown options: the same records (id, dataSource_value unchanged) plus a Title Case "label"
   *  for display only. Rebuilt only when the list itself is reloaded, so the dropdown keeps a stable array. */
  get dataSourceOptions(): any[] {
    if (this.sourceOptionsFor !== this.dataSourceList) {
      this.sourceOptionsFor = this.dataSourceList;
      this.sourceOptionsCache = (this.dataSourceList || []).map((d: any) =>
        ({ ...d, label: this.dataSourceLabel(d?.dataSource_value) }));
    }
    return this.sourceOptionsCache;
  }

  /** Data Source master record "Existing Data" (migration library/0013_existing_data_source), matched on name. */
  private static readonly EXISTING_DATA = 'EXISTING DATA';

  private get existingDataSourceId(): number | null {
    const src = (this.dataSourceList || []).find((d: any) =>
      String(d?.dataSource_value || '').trim().toUpperCase() === ItemMaster2.EXISTING_DATA) as any;
    return src ? src.id : null;
  }

  /**
   * "Existing Data" as Data Source, kept in step with the Value column (runs on every change check, cheap):
   *  - a row with a value and no source yet gets Existing Data (a source already picked by the user or the
   *    part number verification is never replaced; AI-filled rows are left alone);
   *  - a row without a value never shows Existing Data (it is cleared; other sources are kept).
   * row.datasource is what Save Draft stores, so the source is saved like any other.
   */
  private applyExistingDataSource(): void {
    const id = this.existingDataSourceId;
    if (id === null) return;   // record not in the master (migration not run): nothing changes
    for (const row of this.enrished_attributeForm as any[]) {
      // a placeholder ("--", "---", "N/A", ...) is not a real value: no Existing Data for it
      const hasValue = !!this.valueText(row) && !this.isPlaceholderValue(row);
      if (hasValue && !row.datasource && !this.aiFilled.has(this.attrId(row))) {
        row.datasource = id;
      } else if (!hasValue && row.datasource === id) {
        row.datasource = null;
      }
    }
  }

  /**
   * Value column holds a placeholder rather than a real value: the PLACEHOLDERS list ("---", "N/A", "TBD", ...)
   * or only dashes / dots ("--", "-", "—"). Used only for the Data Source cell (no Existing Data, "--" shown);
   * the "No placeholder values" validation keeps using isPlaceholder() unchanged.
   */
  isPlaceholderValue(row: any): boolean {
    return this.isPlaceholder(row) || /^[\s.\-–—]+$/.test(this.valueText(row));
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

  /** status of one attribute-verify/ result; an older server without "status" falls back to value found = Check */
  private verifyState(r: any): AttrVerify['state'] {
    if (r?.status === 'verified' || r?.status === 'check' || r?.status === 'review') return r.status;
    return r?.valid ? 'check' : 'review';
  }

  verifyTitle(r: AttrVerify): string {
    return [r.reason, r.source_url, r.snippet ? `“${r.snippet}”` : ''].filter(Boolean).join('\n');
  }

  /** Any change to a value, a source URL or the manufacturer references schedules a (debounced) re-check. */
  ngDoCheck(): void {
    this.applyDeepLinkItem();
    this.editLock.setCode(this.attachItemCode);   // saved / other material: the previous one's lock is given back
    if (!this.hasItem || !this.enrished_attributeForm?.length) return;
    this.applyExistingDataSource();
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
    this.clearGoogle();
    this.stopFit();
    this.resetAttrVerify();
    // tab closed / logged out: its saved state goes too (a browser refresh never destroys the page)
    try { if (this.tabPath) sessionStorage.removeItem(this.stateKey); } catch { /* storage blocked */ }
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
            ? { state: this.verifyState(r), reason: r.reason || '',
                source_url: r.source_url || '', snippet: r.snippet || '', forKey: s.sig }
            : { state: 'review', reason: 'Not checked.', forKey: s.sig };
        }
      },
      error: () => {
        done();
        for (const s of sent) {
          this.attrVerify[s.id] = { state: 'review', reason: 'Verification could not be run. Change the value or source to retry.', forKey: s.sig };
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
    if (this.isAddManufacturerReference) this.googleAutoSearch(record);   // the row was accepted
  }

  override onRowEditInitManufacture(record: any): void {
    super.onRowEditInitManufacture(record);
    this.googleKeyBeforeEdit[record.uuid] = this.mpnKey(record);
  }

  /** Manufacturer Name column (read-only). Looked up by the selected manufacturer first, so the name follows
   *  a change of the number at once; the name loaded with the record is used until the list has loaded. */
  manufacturerName(record: any): string {
    if (!record.manufacturer) return '';
    return this.manufacturersList.find(mf => mf.id === record.manufacturer)?.manufacturer_name
      || record.manufacturer_name || '';
  }

  // ---------- part number verification (Gemini + source evidence, backend) ----------

  /** Base-class hook: enrichment data (attributes + manufacturer rows) has loaded. */
  protected override afterEnrichmentLoaded(): void {
    this.loadAttachments();
    this.rememberLoadedSelection();   // what Reset reloads
    this.poTextOriginal = this.normText(this.enrichedText('po_text'));   // baseline for "Edited"
    this.applyPendingEdits();   // after a browser refresh: this tab's unsaved edits (none otherwise)
    this.resetAttrVerify();
    this.clearMpn();
    this.verifyAll(false);
  }

  private mpnKey(record: any): string {
    const mpn = (record?.manufacturer_part_number || '').replace(/[^A-Za-z0-9]/g, '').toUpperCase();
    return `${record?.manufacturer || ''}|${mpn}`;
  }

  /** Web Validation column: hidden for a material without any Manufacturer + Part Number. */
  get showWebValidation(): boolean {
    return !this.enrished_attributeForm.length   // nothing loaded yet: usual empty table
      || this.enrished_manufacturer_reference.some(r => this.canVerify(r));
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
    this.clearGoogle();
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

      this.setSourcedValue(row, a);
    }
  }

  /** Put a value confirmed on a source page (with its source) in an attribute row, tagged "AI" until the user changes it. */
  private setSourcedValue(row: any, a: Pick<MpnAttribute,
    'attribute_id' | 'value_id' | 'value_text' | 'value_abbreviation' | 'datasource_id' | 'source_url'>): void {
    row.value_id = a.value_id;
    row.value_details = { id: a.value_id, item_value_description: a.value_text,
                          item_value_abbreviation: a.value_abbreviation };
    row.valueText = a.value_text;
    if (a.datasource_id) row.datasource = a.datasource_id;
    row.dataURL = a.source_url;
    this.aiFilled.add(a.attribute_id);
    this.aiFilledValue.set(a.attribute_id, a.value_id!);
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

  // ---------- Google specification search (Gemini, on the server): automatic after a part number is entered, or on click ----------

  private static readonly SPEC_SECTIONS: { key: GoogleSpec['section']; title: string }[] = [
    { key: 'ELECTRICAL', title: 'Electrical Specifications' },
    { key: 'MECHANICAL', title: 'Mechanical Specifications' },
    { key: 'TECHNICAL', title: 'Technical Specifications' },
    { key: 'GENERAL', title: 'General Specifications' },
  ];

  /** The query the server searches for this row; the user only enters the part number. */
  specQuery(record: any): string {
    return `${(record?.manufacturer_part_number || '').trim()} specification`;
  }

  /** Searches of the rows as they are now, for the Part Number Verification container. */
  get googleRows(): { record: any; search: GoogleSearch }[] {
    return this.enrished_manufacturer_reference
      .map((record: any) => ({ record, search: this.googleSearches[record.uuid] }))
      .filter(x => x.search?.forKey === this.mpnKey(x.record));
  }

  trackGoogle(_: number, x: { record: any }): number {
    return x.record.uuid;
  }

  isSearching(record: any): boolean {
    const g = this.googleSearches[record.uuid];
    return !!g?.busy && g.forKey === this.mpnKey(record);
  }

  /** A row was entered or its manufacturer / part number changed: search once, after a short pause. */
  private googleAutoSearch(record: any): void {
    const uuid = record.uuid;
    const key = this.mpnKey(record);
    const before = this.googleKeyBeforeEdit[uuid];
    delete this.googleKeyBeforeEdit[uuid];
    clearTimeout(this.googleTimers[uuid]);
    if (!this.canVerify(record) || before === key) return;
    this.googleTimers[uuid] = setTimeout(() => {
      const row: any = this.enrished_manufacturer_reference.find(r => r.uuid === uuid);
      if (row && this.mpnKey(row) === key) this.searchSpecs(row);
    }, ItemMaster2.GOOGLE_DEBOUNCE_MS);
  }

  /** Search Specifications button: always a fresh search; brings its result into view. */
  onSearchSpecs(record: any): void {
    this.searchSpecs(record);
    setTimeout(() => this.host.querySelector('.mpn-panel')?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }));
  }

  /** Google Search for this exact part number. Only shows the result: attributes change when the user clicks Save. */
  private searchSpecs(record: any): void {
    if (!this.hasItem || !this.canVerify(record)) return;
    clearTimeout(this.googleTimers[record.uuid]);
    this.googleSearches[record.uuid]?.sub?.unsubscribe();
    const search: GoogleSearch = { forKey: this.mpnKey(record), busy: true, error: '', result: null, sections: [], suggestions: null };
    this.googleSearches[record.uuid] = search;
    this.mpnPanelOpen = true;
    search.sub = this.apiService.create<any>('mpn-verify/google', {
      manufacturer_id: record.manufacturer,
      mpn: (record.manufacturer_part_number || '').trim(),
      item_code: this.formData.item_code,
      template_id: this.formData.template_id,
    }).subscribe({
      next: (res: any) => {
        const result = res as GoogleCheck;
        search.busy = false;
        search.result = result;
        // a page Google did not read itself: the user has to tick the value
        result.specifications.forEach(s => s.selected = s.page_read);
        search.sections = ItemMaster2.SPEC_SECTIONS
          .map(x => ({ title: x.title, specs: result.specifications.filter(s => s.section === x.key) }))
          .filter(x => x.specs.length);
        // Google's own HTML; shown in a sandboxed frame (no scripts, no access to this page)
        search.suggestions = result.suggestions
          ? this.sanitizer.bypassSecurityTrustHtml(`<base target="_blank">${result.suggestions}`) : null;
      },
      error: err => {
        search.busy = false;
        search.error = err?.error?.error || 'The search failed. Check the connection and try again.';
      },
    });
  }

  /** Cancel: discard everything proposed for this row, also an answer still on its way. */
  cancelSpecs(record: any): void {
    this.googleSearches[record.uuid]?.sub?.unsubscribe();
    delete this.googleSearches[record.uuid];
  }

  private clearGoogle(): void {
    Object.values(this.googleSearches).forEach(g => g.sub?.unsubscribe());
    Object.values(this.googleTimers).forEach(t => clearTimeout(t));
    this.googleSearches = {};
    this.googleTimers = {};
    this.googleKeyBeforeEdit = {};
  }

  private specTarget(s: GoogleSpec): any {
    return s.attribute_id == null ? null : this.enrished_attributeForm.find(r => this.attrId(r) === s.attribute_id);
  }

  specCurrent(s: GoogleSpec): string {
    return this.valueText(this.specTarget(s));
  }

  /** Save may fill this one: its attribute is empty (or "---") and the value is in the Value Master. */
  canFillSpec(g: GoogleSearch, s: GoogleSpec): boolean {
    const row = this.specTarget(s);
    return !!g.result?.can_fill && s.status === 'MATCHED' && !!s.value_id && !!row && !this.isFilled(row);
  }

  /** What Save would do with a specification, for the attributes as they are now. */
  specOutcome(g: GoogleSearch, s: GoogleSpec): { label: string; cls: string; title: string } {
    const row = this.specTarget(s);
    if (row && this.isFilled(row)) return { label: 'Kept existing value', cls: 'mpn-processing', title: 'Current value: ' + this.valueText(row) };
    if (!row) return { label: 'Not in Value Master', cls: 'mpn-unverified', title: 'This class has no such attribute' };
    if (s.status === 'REVIEW') return { label: 'Values differ', cls: 'mpn-partial', title: 'Different values were found for this attribute' };
    if (s.status === 'DUPLICATE') return { label: 'Duplicate', cls: 'mpn-unverified', title: 'The same value is listed above' };
    if (!s.value_id) return { label: 'Not in Value Master', cls: 'mpn-partial', title: 'The Value Master has no such value' };
    if (!this.canFillSpec(g, s)) return { label: 'Not filled', cls: 'mpn-partial', title: 'The product does not match this material' };
    return { label: 'To be filled', cls: 'mpn-verified', title: 'Filled when you click Save' };
  }

  specsToFill(g: GoogleSearch): GoogleSpec[] {
    return (g.result?.specifications ?? []).filter(s => s.selected && this.canFillSpec(g, s));
  }

  /** Save: put the ticked values in their empty attributes, tagged AI. Save Draft / Submit then store the material. */
  saveSpecs(g: GoogleSearch): void {
    if (!this.specsToFill(g).length || !this.beginEdit()) return;
    let filled = 0;
    for (const s of this.specsToFill(g)) {
      this.setSourcedValue(this.specTarget(s), {
        attribute_id: s.attribute_id!, value_id: s.value_id, value_text: s.value_text,
        value_abbreviation: s.value_abbreviation, datasource_id: s.datasource_id, source_url: s.source_url,
      });
      this.aiConflicts.delete(s.attribute_id!);   // the user has decided
      filled++;
    }
    this.notify.success('Specifications added', `${filled} attribute(s) filled. Use Save Draft or Submit to store them.`);
  }

  specSource(type: string): string {
    return type === 'MANUFACTURER' ? 'Manufacturer website' : type === 'DATASHEET' ? 'Manufacturer datasheet'
      : 'Distributor / other website';
  }

  googleStatus(status: GoogleCheck['status']): { label: string; cls: string } {
    switch (status) {
      case 'VERIFIED': return { label: 'Verified', cls: 'mpn-verified' };
      case 'PART_MISMATCH':
      case 'MFR_MISMATCH': return { label: 'Not Verified', cls: 'mpn-invalid' };    // the message says which one
      case 'NOT_FOUND': return { label: 'Not Found', cls: 'mpn-unverified' };
      default: return { label: 'Not checked', cls: 'mpn-unverified' };
    }
  }

  /** API status: Google itself, shown apart from the part number's verification status. */
  googleApi(g: GoogleSearch): { label: string; cls: string } {
    if (g.busy) return { label: 'Search in Progress', cls: 'mpn-processing' };
    if (g.result?.api_status === 'CONNECTED') return { label: 'Connected', cls: 'mpn-verified' };
    if (g.result?.api_status === 'QUOTA_EXCEEDED') return { label: 'Quota Exceeded', cls: 'mpn-partial' };
    return { label: 'API Error', cls: 'mpn-invalid' };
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
