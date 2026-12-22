import { Component } from '@angular/core';
import { RouterLink } from '@angular/router';
import { MyRequestList } from '../../shared/my-request-list';
import { SharedModule } from '../../shared/shared-module';

/**
 * Returned Items (My Work, route audit-trail): the requests returned to the user for correction, with who returned them and why.
 * Workflow History is the Team Leader / Admin screen.
 */
@Component({
  selector: 'app-audit-trail',
  imports: [SharedModule, RouterLink],
  templateUrl: './audit-trail.html',
  styleUrl: '../../shared/_my-work-page.scss',
  host: { class: 'wf-scope' },   // Workflow orange buttons (styles.scss)
})
export class AuditTrail extends MyRequestList {
  protected readonly listStatus = 'REJECTED';
}
