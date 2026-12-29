import { Component, ViewChild } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { ImportExcel } from '../../shared/import-excel/import-excel';
import { ApiService } from '../../services/apiservice';
import { ConfirmationService } from 'primeng/api';
import { NotificationService } from '../../services/notification-service';
import { NgForm } from '@angular/forms';
import { BaseCrudComponent } from '../../shared/base-crud.component';
import { ErrorHandlerService } from '../../services/error-handler.service';


@Component({
  selector: 'app-project-config',
  imports: [SharedModule],
  templateUrl: './project-config.html',
  styleUrl: './project-config.scss',
})
export class ProjectConfig extends BaseCrudComponent<ProjectConfigModel> {

  endpoint = 'project-configuration';
  formData: ProjectConfigModel = { project_code: '', client_name: '', no_of_user: '', coding_logic: '', type_of_logic: '', short_desc_delimiter: '', nm_code_length: 0, seq_code_prefix: 0, remarks: null };
  CodinglogicList: string[] = ['Auto', 'Existing'];
  TypeoflogicList: string[] = ['NM Based'];
  /** Project shown in the form; the first one (Project 1100) until another is picked. */
  selectedProjectId: number | null = null;
  selectedDelimiter: string | null = null;
  selectedNMcodeLength: number | null = null;
  selectedSeqcodePrefix: number | null = null;
  delimiters = [

    { name: 'Comma (,)', key: ',' },
    { name: 'Space', key: ' ' }
  ];

  NMcodeList: number[] = [7, 8, 12];
  SeqcodeprefixList: number[] = [3, 4, 6];


  constructor(apiService: ApiService,
    confirmationService: ConfirmationService,
    notify: NotificationService,
    errorHandlerService: ErrorHandlerService
  ) {
    super(apiService, confirmationService, notify, errorHandlerService);
  }

  override onSubmit(form: NgForm) {

    if (this.formData.coding_logic === '' || this.formData.coding_logic == null) {
      form.form.markAllAsTouched();
      form.form.setErrors({ 'invalid': true });
      return;
    }

    if (this.formData.coding_logic != null && this.formData.coding_logic === 'Auto') {
      if (this.selectedDelimiter == null || this.selectedNMcodeLength == null || this.selectedSeqcodePrefix == null ||
        this.selectedDelimiter === '' || this.selectedNMcodeLength === 0 || this.selectedSeqcodePrefix === 0 ||
        !this.formData.type_of_logic) {
        form.form.markAllAsTouched();
        form.form.setErrors({ 'invalid': true });
        return;
      }
    }

    if(this.formData.coding_logic === 'Auto') {
    this.formData.short_desc_delimiter = this.selectedDelimiter!;
    this.formData.nm_code_length = this.selectedNMcodeLength!;
    this.formData.seq_code_prefix = this.selectedSeqcodePrefix!;
    } else {
      this.formData.short_desc_delimiter = '';
      this.formData.nm_code_length = 0;
      this.formData.seq_code_prefix = 0;
       this.formData.type_of_logic = '';
    } 

    super.onSubmit(form);
  }

  override loadData(): void {
    this.apiService.getAll<ProjectConfigModel>(this.endpoint).subscribe({
      next: (data) => {
        this.pageData = data;

        if (data && data.length > 0) {
          this.pageData = [...data].sort((a, b) => a.id! - b.id!);
          this.showProject(this.pageData.find(p => p.id === this.selectedProjectId) ?? this.pageData[0]);
        } else {
          // No record → create mode
          this.isEditMode = false;
        }
      },
      error: (err) =>
        this.errorHandlerService.handleAndAssign(
          err,
          msg => this.apiErrorMessage = msg,
          'Load Failed'
        ),
    });
  }

  /** Project picked in the list: its saved configuration in the form. */
  onProjectChange(id: number): void {
    const project = this.pageData.find(p => p.id === id);
    if (project) this.showProject(project);
  }

  private showProject(project: ProjectConfigModel): void {
    this.apiErrorMessage = null;
    this.selectedProjectId = project.id!;
    this.formData = { ...project };
    this.isEditMode = true;

    // Sync extra UI fields
    this.selectedDelimiter = this.formData.short_desc_delimiter;
    this.selectedNMcodeLength = this.formData.nm_code_length;
    this.selectedSeqcodePrefix = this.formData.seq_code_prefix;
  }

  onCodingLogicChange(value: string) {
    this.formData.coding_logic = value;

    if (value === 'Existing') {
      // Reset dependent fields
      this.formData.type_of_logic = '';
      this.formData.short_desc_delimiter = '';
      this.formData.nm_code_length = 0;
      this.formData.seq_code_prefix = 0;

      this.selectedDelimiter = null;
      this.selectedNMcodeLength = null;
      this.selectedSeqcodePrefix = null;
    }
  }


}

