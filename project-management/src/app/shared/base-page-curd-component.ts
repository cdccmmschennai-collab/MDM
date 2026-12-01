import { Directive, ViewChild, inject } from '@angular/core';
import { Router } from '@angular/router';
import { Permission } from '../services/menu.service';
import { PermissionService } from '../services/permission.service';
import { NgForm } from '@angular/forms';
import { ConfirmationService } from 'primeng/api';
import { ApiService } from '../services/apiservice';
import { NotificationService } from '../services/notification-service';
import { ErrorHandlerService } from '../services/error-handler.service';
import { ImportExcel } from './import-excel/import-excel';
import { Observable,of } from 'rxjs';
import { Table } from 'primeng/table';


@Directive()
export abstract class BasePageCurdComponent<T> {
  
  abstract endpoint: string;
  pageData: T[] = [];
  abstract formData: T;
  isEditMode = false;
  apiErrorMessage: string | null = '';

  // Role permissions for the current screen (route = first URL segment = core_page.route)
  protected permissionService = inject(PermissionService);
  private routerForPerm = inject(Router);
  get pageRoute(): string { return PermissionService.routeOf(this.routerForPerm.url); }
  get perm(): Permission { return this.permissionService.permsFor(this.pageRoute); }
  /** Add needs Create, Update needs Edit. */
  get canSave(): boolean { return this.isEditMode ? this.perm.edit : this.perm.create; }
  @ViewChild(ImportExcel) excelchild?: ImportExcel;
  totalRecords = 0;
  rows = 50; 
  currentPage = 1;
  searchText: string = '';
  @ViewChild('dt1') table!: Table;

  constructor(
    protected apiService: ApiService,
    protected confirmationService: ConfirmationService,
    protected notify: NotificationService,
    protected errorHandlerService: ErrorHandlerService
  ) {}

  
  ngOnInit(): void {
    this.loadData();    
  }
  
  loadData(page: number = 1): void {
    this.apiService.getAllWithPage<T>(this.endpoint, page, this.rows, this.searchText).subscribe({
      next: (res) => {
        this.pageData = res.results;     // ✅ correct
        this.totalRecords = res.count;   // ✅ correct
        this.currentPage = page;
        this.notify.success('Data Loaded', 'Page data loaded successfully');
      },
      error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Load Failed'),
    });
  }

  onSubmit(form: NgForm): void {
    form.form.markAllAsTouched();
    if (!form.valid) return;
    if (!this.canSave) {
      this.notify.error('Not allowed', 'Your role cannot ' + (this.isEditMode ? 'edit' : 'add') + ' records on this screen.');
      return;
    }

    if (this.isEditMode && this.getFormId()) {
      this.updateRecord(form);
    } else {
      this.createRecord(form);
    }
  }

  protected createRecord(form: NgForm): void {
    this.apiService.create<T>(this.endpoint, this.formData).subscribe({
      next: () => {
        this.loadData();
        this.resetForm(form);
        this.notify.success('Record Created', 'The item has been added successfully.');
      },
      error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Create Failed'),
    });
  }

  protected updateRecord(form: NgForm): void {
    const id = this.getFormId();
    if (!id) return;

    this.apiService.update<T>(this.endpoint, id, this.formData).subscribe({
      next: () => {
        this.loadData();
        this.resetForm(form);
        this.notify.success('Record Updated', 'Changes have been saved.');
      },
      error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Save Failed'),
    });
  }

  deleteRecord(id: number | string): void {
     this.apiErrorMessage= ''
    this.confirmationService.confirm({
      message: 'Are you sure that you want to proceed?',
      header: 'Confirmation',
      closable: true,
      closeOnEscape: true,
      icon: 'pi pi-exclamation-triangle',
      rejectButtonProps: { label: 'No', severity: 'secondary', outlined: true },
      acceptButtonProps: { label: 'Yes' },
      accept: () => {
        this.apiService.delete(this.endpoint, id).subscribe({
          next: () => {
            this.pageData = this.pageData.filter(item => this.getItemId(item) !== id);
            this.notify.success('Record Deleted', 'The item has been removed.');
          },
          error: (err) => this.errorHandlerService.handleAndAssign(err, msg => this.apiErrorMessage = msg, 'Delete Failed'),
        });
      },
      reject: () => {},
    });
  }

  /**
   * Edit an existing record.
   */
  editRecord(data: T): void {
    this.formData = { ...data };
    this.isEditMode = true;
  }

  /**
   * Reset form and clear errors.
   */
  resetForm(form: NgForm): void {
    form.resetForm();
    this.formData = {} as T;
    this.isEditMode = false;
    this.apiErrorMessage = null;
  }

  /**
   * Handle file upload completion.
   */
  handleFile(file: any): void {
    this.apiErrorMessage = null;
    this.loadData();
  }

  /**
   * Trigger Excel download via ImportExcel component.
   */
  onDownloadData(): void {
    this.excelchild?.onDownloadData();
  }

  /**
   * Get the ID from the current form data.
   * Child components can override if ID field name differs.
   */
  protected getFormId(): number | string | undefined {
    return (this.formData as any)?.id;
  }

  /**
   * Get the ID from a data item.
   * Child components can override if ID field name differs.
   */
  protected getItemId(item: T): number | string | undefined {
    return (item as any)?.id;
  }

  deleteAllRecord(actionName:string): Observable<any>  {
     this.apiErrorMessage= ''
      return new Observable(observer => {
    this.confirmationService.confirm({
      message: 'Are you sure that you want to proceed?',
      header: 'Confirmation',
      closable: true,
      closeOnEscape: true,
      icon: 'pi pi-exclamation-triangle',
      rejectButtonProps: { label: 'No', severity: 'secondary', outlined: true },
      acceptButtonProps: { label: 'Yes' },

      accept: () => {
        this.apiService.deleteAll(this.endpoint + '/' + actionName).subscribe({
          next: (res) => {
            this.notify.success('Records Deleted', 'All records deleted successfully');
            this.pageData = [];
            observer.next(res);
            observer.complete();
          },
          error: (err) => {
            this.errorHandlerService.handleAndAssign(
              err,
              msg => this.apiErrorMessage = msg,
              'Delete Failed'
            );
            observer.error(err);
          }
        });
      },

      reject: () => {
        observer.complete(); // user cancelled
      }
    });
  });

  }

  loadLazy(event: any) {
  const page = (event.first / 50) + 1; // always 50
  this.loadData(page);
}

  onSearchClick() {    
     this.table.first = 0;
    this.loadData(1); // always start from first page
  }

  clearSearch() {
    this.searchText = '';
    this.table.first = 0;
    this.loadData(1);
  }
}

