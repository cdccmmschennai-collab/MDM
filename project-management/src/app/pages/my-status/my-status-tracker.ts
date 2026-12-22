import { Component } from '@angular/core';
import { MyRequestRow } from '../../services/workflow.service';
import { MyRequestList } from '../../shared/my-request-list';
import { SharedModule } from '../../shared/shared-module';

/**
 * My Status, second container: every request the user has sent (submitted, waiting for the PM, returned,
 * completed), latest first, with its current status. Same list as Submitted Items (GET my-requests/?status=SENT),
 * so it follows the workflow by itself: a request moves from Submitted to Returned / Completed as it is decided.
 */
@Component({
  selector: 'app-my-status-tracker',
  imports: [SharedModule],
  templateUrl: './my-status-tracker.html',
  styleUrls: ['../../shared/_my-work-page.scss', './my-status.scss'],
})
export class MyStatusTracker extends MyRequestList {
  protected readonly listStatus = 'SENT';

  isReturned(row: MyRequestRow): boolean {
    return row.status === 'REJECTED';
  }

  /** Returned: when it was returned; otherwise when it was (last) submitted. */
  eventAt(row: MyRequestRow): string | null {
    return this.isReturned(row) ? row.decided_at : row.submitted_at;
  }
}
