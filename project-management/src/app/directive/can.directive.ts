import { Directive, ElementRef, Input, OnDestroy, OnInit, Renderer2 } from '@angular/core';
import { Router } from '@angular/router';
import { Subscription } from 'rxjs';
import { PermissionAction, PermissionService } from '../services/permission.service';

/**
 * Hides an element unless the user's role allows the action on the current screen.
 *
 *   <button appCan="delete" ...>                          one action
 *   <button appCan="create,edit" ...>                     any of several
 *   <button [appCan]="isEditMode ? 'edit' : 'create'">    dynamic
 *   <button appCan="view" appCanRoute="item-master">      another screen
 *
 * Uses display:none (not a structural directive) so it can sit next to *ngIf.
 * The backend enforces the same permissions; this is UI only.
 */
@Directive({
  selector: '[appCan]',
  standalone: true,
})
export class CanDirective implements OnInit, OnDestroy {
  private actions: PermissionAction[] = [];
  private route = '';
  private sub?: Subscription;
  private originalDisplay: string | null = null;
  private captured = false;

  @Input() set appCan(value: string | PermissionAction | PermissionAction[] | null | undefined) {
    const list = Array.isArray(value) ? value : String(value ?? '').split(',');
    this.actions = list.map(a => a.trim()).filter(Boolean) as PermissionAction[];
    this.update();
  }

  @Input() set appCanRoute(value: string | null | undefined) {
    this.route = value ?? '';
    this.update();
  }

  constructor(
    private el: ElementRef<HTMLElement>,
    private renderer: Renderer2,
    private permissions: PermissionService,
    private router: Router,
  ) {}

  ngOnInit(): void {
    this.sub = this.permissions.menu$.subscribe(() => this.update());
  }

  ngOnDestroy(): void {
    this.sub?.unsubscribe();
  }

  private update(): void {
    if (!this.el) return;
    if (!this.captured) {
      // remember the author's inline display before we ever touch it
      this.originalDisplay = this.el.nativeElement.style.display || null;
      this.captured = true;
    }
    const route = this.route || PermissionService.routeOf(this.router.url);
    const allowed = this.actions.length > 0 && this.permissions.can(route, this.actions);
    if (allowed) {
      if (this.originalDisplay) {
        this.renderer.setStyle(this.el.nativeElement, 'display', this.originalDisplay);
      } else {
        this.renderer.removeStyle(this.el.nativeElement, 'display');
      }
    } else {
      this.renderer.setStyle(this.el.nativeElement, 'display', 'none');
    }
  }
}
