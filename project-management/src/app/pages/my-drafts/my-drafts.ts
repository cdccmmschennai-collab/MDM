import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MyRequestList } from '../../shared/my-request-list';
import { SharedModule } from '../../shared/shared-module';

/** My Drafts (My Work): the user's saved, not submitted requests, to reopen and finish. */
@Component({
  selector: 'app-my-drafts',
  imports: [SharedModule, RouterLink],
  templateUrl: './my-drafts.html',
  styleUrl: '../../shared/_my-work-page.scss',
  host: { class: 'wf-scope' },   // Workflow orange buttons (styles.scss)
})
export class MyDrafts extends MyRequestList {
  protected readonly listStatus = 'DRAFT';
}
