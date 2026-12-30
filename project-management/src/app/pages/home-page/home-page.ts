import { Component } from '@angular/core';
import { MenuSections } from '../../shared/menu-sections/menu-sections';

/** Home page of the users without My Work: every menu section with its tiles. For the others My Work is the Home page
 *  and shows the same sections below its own tiles (pageGuard sends them there). */
@Component({
  selector: 'app-home-page',
  imports: [MenuSections],
  template: '<div class="mw-page"><app-menu-sections></app-menu-sections></div>',
  styleUrl: '../my-work/my-work.scss',
})
export class HomePage {}
