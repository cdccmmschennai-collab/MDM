import { Component } from '@angular/core';
import { ProgressSpinner } from 'primeng/progressspinner';
import { TabsModule } from 'primeng/tabs';
import { SharedModule } from '../../shared/shared-module';
import { ItemMaster } from '../item-master/item-master';

type Tone = 'ok' | 'warn' | 'muted' | 'error';
type TextKey = 'po_text' | 'basic_text' | 'inspection_text' | 'internal_comments';

interface ValidationCheck {
  label: string;
  status: string;
  tone: Tone;
}

/**
 * Item Master 2: "Enrichment" layout. Same data logic as Item Master / Item Master 1 (inherited
 * unchanged: loading, cascading dropdowns, value search, manufacturer rows, saveEnrichedData).
 * This class only adds display helpers; status, validation and history are derived on the client.
 */
@Component({
  selector: 'app-item-master-2',
  imports: [SharedModule, ProgressSpinner, TabsModule],
  templateUrl: './item-master-2.html',
  styleUrl: './item-master-2.scss',
})
export class ItemMaster2 extends ItemMaster {
  /** Same placeholder list as the backend reports (library/report.py PLACEHOLDER_VALUES). */
  private static readonly PLACEHOLDERS = new Set(['---', 'NA', 'N/A', 'TBD', '.', '0', 'NIL', 'UNKNOWN']);
  readonly TEXT_LIMIT = 4000;

  /** Right-side tabs: each shows Enriched (editable, saved) above Existing (Item Source, read-only). */
  readonly textTabs: { key: TextKey; label: string }[] = [
    { key: 'po_text', label: 'PO Text' },
    { key: 'basic_text', label: 'Basic Text' },
    { key: 'inspection_text', label: 'Inspection Text' },
    { key: 'internal_comments', label: 'Internal Comments' },
  ];
  rightTab: TextKey = 'po_text';
  validationChecks: ValidationCheck[] = [];
  validated = false;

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
    this.onItemCodeChange({ value: target.id });   // existing load path
    this.resetValidation();
  }

  onMaterialChange(event: any): void {
    this.onItemCodeChange(event);
    this.resetValidation();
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
    const mfr = this.enrished_manufacturer_reference;
    const badMfr = mfr.filter(m => this.mfrCheck(m) !== 'Valid').length;
    const po = (this.enrshed_item_source?.po_text || '').trim();

    this.validationChecks = [
      { label: 'Material selected', ...(this.hasItem ? this.pass() : this.fail('Missing')) },
      { label: 'Mandatory attributes filled',
        ...(missing ? this.fail(`${missing} missing`) : this.pass(`${this.mandatoryFilled}/${this.mandatoryTotal}`)) },
      { label: 'No placeholder values', ...(placeholders ? this.fail(`${placeholders} found`) : this.pass()) },
      { label: 'Values have a source reference',
        ...(unsourced ? this.warn(`${unsourced} without source`) : this.pass()) },
      { label: 'PO text present', ...(po ? this.pass() : this.warn('Empty')) },
      { label: 'Manufacturer reference', ...(mfr.length ? this.pass(`${mfr.length}`) : this.warn('None')) },
      { label: 'Manufacturer rows valid', ...(badMfr ? this.fail(`${badMfr} to review`) : this.pass()) },
    ];
    this.validated = true;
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

  // ---------- manufacturer ----------

  mfrCheck(record: any): 'Valid' | 'Review' {
    const ok = record.material_number == this.formData.item_code
      && !!record.manufacturer
      && !!(record.manufacturer_part_number || '').trim();
    return ok ? 'Valid' : 'Review';
  }
}
