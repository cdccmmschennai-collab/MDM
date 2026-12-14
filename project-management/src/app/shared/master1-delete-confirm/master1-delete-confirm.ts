import { Component, Input } from '@angular/core';
import { ConfirmDialog } from 'primeng/confirmdialog';

/**
 * Master 1 delete confirmation popup: the page's own <p-confirmdialog> with the Master 1 design
 * (orange warning icon, clear message, Yes first / No second, orange-outline buttons).
 *
 * Used in place of <p-confirmdialog /> on Master 1 pages only. It shows the confirmations the page
 * already raises (deleteRecord / deleteAllRecord in the shared base classes), through the page's
 * ConfirmationService. Yes = PrimeNG onAccept() (runs the page's existing delete), No / X / Esc =
 * onReject() / close (nothing deleted). No delete, API or business logic lives here.
 */
@Component({
  selector: 'app-master1-delete-confirm',
  imports: [ConfirmDialog],
  templateUrl: './master1-delete-confirm.html',
  styleUrl: './master1-delete-confirm.scss',
})
export class Master1DeleteConfirm {
  /** Main line of the popup. */
  @Input() text = 'Are you sure you want to delete this record?';
  /** Smaller line under it. */
  @Input() subText = 'This action cannot be undone.';
}
