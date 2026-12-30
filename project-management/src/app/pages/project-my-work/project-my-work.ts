import { Component } from '@angular/core';
import { SharedModule } from '../../shared/shared-module';
import { MyWork } from '../my-work/my-work';
import { MenuSections } from '../../shared/menu-sections/menu-sections';
import { WeeklyProductionCard } from '../my-work/weekly-production';

/** Project 1101 > My Work: the page of Project 1100 with this project's screens. The server counts the materials of the
 *  project that is open (ex3/workflow/project_work.py). */
@Component({
  selector: 'app-project-my-work',
  imports: [SharedModule, WeeklyProductionCard, MenuSections],
  templateUrl: '../my-work/my-work.html',
  styleUrls: ['../my-work/my-work.scss', '../my-work/my-work-tiles.scss'],
})
export class ProjectMyWork extends MyWork {
  override readonly cards: MyWork['cards'] = [
    {
      title: 'Material Code Generation', icon: 'pi pi-plus-circle', route: 'enrichment-queue',
      subtitle: 'Enter a material, generate its code and submit it',
    },
    {
      title: 'My Drafts', icon: 'pi pi-file-edit', route: 'my-drafts',
      subtitle: 'Continue the materials you saved as draft',
      count: s => s.drafts,
    },
    {
      title: 'Submitted Items', icon: 'pi pi-send', route: 'submitted-items',
      subtitle: 'Your submitted materials and their current status',
      count: s => s.submitted + s.returned + s.completed,
    },
    {
      title: 'All Materials', icon: 'pi pi-box', route: 'all-materials',
      subtitle: 'View all materials and their current status',
      count: s => s.materials,
    },
    {
      title: 'Returned Items', icon: 'pi pi-history', route: 'returned-items',
      subtitle: 'Items returned to you, with the reason',
      hint: s => s.returned ? `${s.returned} returned for correction` : '',
    },
    {
      title: 'My Status', icon: 'pi pi-chart-bar', route: 'my-status',
      subtitle: 'Overall summary of your work',
    },
    {
      title: 'Daily Production', icon: 'pi pi-gauge', route: 'daily-production',
      subtitle: 'Your work per day against the daily target',
    },
    {
      title: 'Missing Attributes – All Attributes', icon: 'pi pi-list-check', route: 'missing-attributes',
      subtitle: 'Materials with attributes not filled in', analysis: 'missing-attributes',
    },
    {
      title: 'Unchanged Material Submissions', icon: 'pi pi-equals', route: 'unchanged-submissions',
      subtitle: 'Submitted again without any change', analysis: 'unchanged-submissions', progress: 'unchanged',
    },
    {
      title: 'Basic Text Enrichment', icon: 'pi pi-align-left', route: 'basic-text-enrichment',
      subtitle: 'Materials submitted with Basic Text', analysis: 'basic-text',
    },
    {
      title: 'Mandatory Attributes Pending', icon: 'pi pi-exclamation-triangle', route: 'mandatory-pending',
      subtitle: 'Partly filled in, mandatory ones missing', analysis: 'mandatory-pending',
    },
  ];
}
