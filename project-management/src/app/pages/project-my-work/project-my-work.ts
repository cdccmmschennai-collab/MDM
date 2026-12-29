import { Component, OnInit } from '@angular/core';
import { RouterLink } from '@angular/router';
import { SharedModule } from '../../shared/shared-module';
import { MaterialSummary, ProjectMaterialService } from '../../services/project-material.service';

/** Project 1101 > My Work: landing page after login, same cards as My Work of Project 1100. Not kept alive: the
 *  counts are read again on every visit. */
@Component({
  selector: 'app-project-my-work',
  imports: [SharedModule, RouterLink],
  templateUrl: './project-my-work.html',
  styleUrl: '../my-work/my-work.scss',
})
export class ProjectMyWork implements OnInit {
  summary: MaterialSummary | null = null;
  loading = true;

  readonly cards: { title: string; subtitle: string; icon: string; route: string; count?: keyof MaterialSummary }[] = [
    { title: 'Material Code Generation', icon: 'pi pi-plus-circle', route: 'enrichment-queue',
      subtitle: 'Enter a material and generate its code' },
    { title: 'My Draft', icon: 'pi pi-file-edit', route: 'my-drafts', count: 'draft',
      subtitle: 'Continue the materials you saved as draft' },
    { title: 'Submitted', icon: 'pi pi-send', route: 'submitted-items', count: 'submitted',
      subtitle: 'Your submitted materials with their codes' },
    { title: 'My Status', icon: 'pi pi-chart-bar', route: 'my-status', count: 'total',
      subtitle: 'Overall summary of all your materials' },
    { title: 'Daily Production', icon: 'pi pi-gauge', route: 'daily-production', count: 'today',
      subtitle: 'Material Codes you generated today' },
  ];

  constructor(private service: ProjectMaterialService) {}

  ngOnInit(): void {
    this.service.summary().subscribe({
      next: s => { this.summary = s; this.loading = false; },
      error: () => this.loading = false,          // the cards still work; their counts show "–"
    });
  }
}
