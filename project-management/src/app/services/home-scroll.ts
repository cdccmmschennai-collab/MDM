import { Injectable } from '@angular/core';
import { BehaviorSubject } from 'rxjs';

/** The section of the Home page to bring into view, by label: set by the top bar, done and cleared by the page itself
 *  (shared/menu-sections) once its sections are on screen. */
@Injectable({ providedIn: 'root' })
export class HomeScroll {
  readonly section$ = new BehaviorSubject<string | null>(null);
}
