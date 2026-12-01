import { Component, OnDestroy } from '@angular/core';
import { TestBed } from '@angular/core/testing';
import { provideRouter, Router, RouteReuseStrategy, RouterOutlet } from '@angular/router';
import { RouterTestingHarness } from '@angular/router/testing';
import { By } from '@angular/platform-browser';
import { Type } from '@angular/core';
import { KeepAliveRouteStrategy } from './keep-alive-route-strategy';

/** Navigates and returns the page rendered inside the shell's outlet. */
async function go<T>(harness: RouterTestingHarness, url: string, type: Type<T>): Promise<T> {
  await harness.navigateByUrl(url);
  harness.detectChanges();
  const el = harness.fixture.debugElement.query(By.directive(type));
  if (!el) throw new Error('Expected ' + type.name + ' at ' + url);
  return el.componentInstance as T;
}

let created = 0;
let destroyed = 0;

@Component({ selector: 'shell', imports: [RouterOutlet], template: '<router-outlet />' })
class ShellPage {}

/** Simulates a screen with work in progress (e.g. Advanced Search criteria + results). */
@Component({ selector: 'page-a', template: '<p class="a">A:{{ work }}</p>' })
class PageA implements OnDestroy {
  work = '';
  constructor() { created++; }
  ngOnDestroy() { destroyed++; }
}

@Component({ selector: 'page-b', template: '<p class="b">B</p>' })
class PageB {}

@Component({ selector: 'login-page', template: '<p>login</p>' })
class LoginPage {}

describe('KeepAliveRouteStrategy', () => {
  beforeEach(() => {
    created = 0;
    destroyed = 0;
    TestBed.configureTestingModule({
      providers: [
        provideRouter([
          { path: 'login', component: LoginPage },
          {
            path: '',
            component: ShellPage,
            data: { keepAliveChildren: true },
            children: [
              { path: 'a', component: PageA },
              { path: 'b', component: PageB },
              { path: 'no-keep', component: PageA, data: { keepAlive: false } },
            ],
          },
        ]),
        { provide: RouteReuseStrategy, useExisting: KeepAliveRouteStrategy },
      ],
    });
  });

  it('keeps the same page instance and its state after navigating away and back', async () => {
    const harness = await RouterTestingHarness.create();
    const first = await go(harness, '/a', PageA);
    first.work = 'search results';

    await go(harness, '/b', PageB);
    const again = await go(harness, '/a', PageA);
    harness.detectChanges();

    expect(again).toBe(first);
    expect(created).toBe(1);
    expect(destroyed).toBe(0);
    expect(harness.routeNativeElement?.textContent).toContain('A:search results');
  });

  it('survives several round trips', async () => {
    const harness = await RouterTestingHarness.create();
    const first = await go(harness, '/a', PageA);
    first.work = 'kept';
    for (let i = 0; i < 3; i++) {
      await go(harness, '/b', PageB);
      expect(await go(harness, '/a', PageA)).toBe(first);
    }
    expect(destroyed).toBe(0);
  });

  it('does not keep a route marked keepAlive: false', async () => {
    const harness = await RouterTestingHarness.create();
    const first = await go(harness, '/no-keep', PageA);
    await go(harness, '/b', PageB);
    const again = await go(harness, '/no-keep', PageA);
    expect(again).not.toBe(first);
    expect(destroyed).toBe(1);
  });

  it('drops kept pages when the shell is left and clear() runs (logout)', async () => {
    const harness = await RouterTestingHarness.create();
    const first = await go(harness, '/a', PageA);
    await go(harness, '/login', LoginPage);
    TestBed.inject(KeepAliveRouteStrategy).clear();   // Layout.ngOnDestroy does this
    expect(destroyed).toBe(1);

    const fresh = await go(harness, '/a', PageA);
    expect(fresh).not.toBe(first);
    expect(fresh.work).toBe('');
  });

  it('is the strategy the router actually uses', () => {
    const router = TestBed.inject(Router);
    expect(router.routeReuseStrategy).toBe(TestBed.inject(KeepAliveRouteStrategy));
  });
});
