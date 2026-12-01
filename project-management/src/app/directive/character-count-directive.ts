import { Directive, ElementRef, HostListener, Optional } from '@angular/core';
import { NgModel } from '@angular/forms';
import { Subscription } from 'rxjs';

@Directive({
  selector: '[charCount]',
  exportAs: 'charCount',
  standalone: true,
})
export class CharacterCountDirective {
  maxChars: number = 0;
  count: number = 0;
  private sub: Subscription | null = null;

  constructor(private el: ElementRef<HTMLInputElement>, @Optional() private ngModel?: NgModel) {}

  ngOnInit() {
    // Read the maxlength attribute automatically
    const attr = this.el.nativeElement.getAttribute('maxlength');
    this.maxChars = attr ? parseInt(attr, 10) : 0;
  }

  ngAfterViewInit() {
    // Initialize count from current value (useful when form resets programmatically)
    const val = this.el.nativeElement.value || '';
    this.count = val.length;

    // If the input is used with NgModel, subscribe to valueChanges so the directive
    // updates when the model is changed programmatically (e.g., form.reset())
    if (this.ngModel && (this.ngModel as any).valueChanges) {
      this.sub = (this.ngModel as any).valueChanges.subscribe((v: any) => {
        const s = v == null ? '' : String(v);
        this.count = s.length;
      });
    }
  }

  @HostListener('input')
  onInput() {
    const input = this.el.nativeElement;
    const value = input.value;

    // Trim if over limit
    if (this.maxChars && value.length > this.maxChars) {
      input.value = value.slice(0, this.maxChars);
    }

    this.count = input.value.length;
  }

  ngOnDestroy() {
    if (this.sub) {
      this.sub.unsubscribe();
      this.sub = null;
    }
  }

}
