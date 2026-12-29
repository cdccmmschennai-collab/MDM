import { Component } from '@angular/core';
import { Subscription } from 'rxjs';
import { SharedModule } from '../../shared/shared-module';
import { ApiService } from '../../services/apiservice';
import { ErrorHandlerService } from '../../services/error-handler.service';

/** Project 1101 > Manufacturer Reference: references entered on the project's materials, view only. */
@Component({
  selector: 'app-project-manufacturer-reference',
  imports: [SharedModule],
  templateUrl: './project-manufacturer-reference.html',
  styleUrl: '../../shared/_project-list-page.scss',
})
export class ProjectManufacturerReference {
  readonly columns: { field: string; label: string }[] = [
    { field: 'manufacturer_name', label: 'Manufacturer' },
    { field: 'manufacturer_part_number', label: 'Part Number' },
    { field: 'oem_part_number', label: 'OEM Part Number' },
    { field: 'oem_model_number', label: 'OEM Model' },
    { field: 'oem_serial_number', label: 'OEM Serial' },
    { field: 'drawing_number', label: 'Drawing Number' },
    { field: 'position_number', label: 'Position Number' },
    { field: 'tag_number', label: 'Tag Number' },
    { field: 'assembly_number', label: 'Assembly Number' },
    { field: 'hers_number', label: 'HERS Number' },
    { field: 'material_status', label: 'Status' },
  ];
  rows: Record<string, string>[] = [];
  total = 0;
  first = 0;
  pageSize = 12;
  search = '';
  loading = true;
  private request?: Subscription;

  constructor(private api: ApiService, private errors: ErrorHandlerService) {}

  load(event?: { first?: number | null; rows?: number | null }): void {
    this.first = event?.first ?? 0;
    this.pageSize = event?.rows ?? this.pageSize;
    this.loading = true;
    this.request?.unsubscribe();
    this.request = this.api.getAllWithPage('manufacturer-reference-1', this.first / this.pageSize + 1, this.pageSize,
      this.search.trim()).subscribe({
        next: page => { this.rows = page.results; this.total = page.count; this.loading = false; },
        error: err => { this.loading = false; this.errors.handle(err, 'Load Failed'); },
      });
  }
}
