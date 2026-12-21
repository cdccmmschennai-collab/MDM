import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MyRequestList } from '../../shared/my-request-list';
import { RequestReview } from '../../shared/request-review/request-review';
import { SharedModule } from '../../shared/shared-module';

/**
 * Submitted Items (My Work): everything the user has submitted, latest first, with its current status
 * (Submitted, Returned or Completed). View shows the change and its full status history.
 */
@Component({
  selector: 'app-submitted-items',
  imports: [SharedModule, RouterLink, RequestReview],
  templateUrl: './submitted-items.html',
  styleUrl: '../../shared/_my-work-page.scss',
  host: { class: 'wf-scope' },   // Workflow orange buttons (styles.scss)
})
export class SubmittedItems extends MyRequestList {
  protected readonly listStatus = 'SENT';

  reviewOpen = false;
  reviewId: number | null = null;

  view(id: number): void {
    this.reviewId = id;
    this.reviewOpen = true;
  }
}
