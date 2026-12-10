import { Injectable, NgZone, OnDestroy, inject } from '@angular/core';
import { Subject } from 'rxjs';
import { environment } from '../../environments/environment';
import { AuthService } from './auth.service';

/** Answer of item-edit-lock/ (ex3/library/edit_lock.py). */
interface LockAnswer { locked: boolean; by_me: boolean; by: string; }

/**
 * Editing lock of the material code on screen. Provide it on the component: every open copy of the page
 * ("Material Enrichment Update", "... Update 2", another browser tab) is then its own editor.
 * The lock itself is on the server; this class asks for it, renews it and gives it back.
 *
 * Plain fetch() instead of HttpClient on purpose: these calls run in the background, so they must not show the
 * loading spinner or log the user out, and the release must still be sent while the page is closing.
 * If the server cannot be reached nothing is blocked here; saving is checked again on the server.
 */
@Injectable()
export class EditLock implements OnDestroy {
  private static readonly POLL_MS = 20_000;   // the server drops a lock that is not renewed for 120 s

  private readonly auth = inject(AuthService);
  private readonly zone = inject(NgZone);

  /** identifies this copy of the page */
  readonly token = Array.from(crypto.getRandomValues(new Uint32Array(4)), n => n.toString(16)).join('');

  /** another copy is editing the material: this one is view-only */
  locked = false;
  /** who has it */
  byMe = true;
  by = '';

  /** editing was refused; `started` = this copy had already been editing (its lock had ended) */
  readonly refused = new Subject<{ started: boolean }>();
  /** the other copy finished; `started` = this copy has edits of its own */
  readonly freed = new Subject<{ started: boolean }>();

  private code = '';
  /** this copy is editing (lock asked for or held) */
  private editing = false;
  /** the server has confirmed the lock at least once for this material */
  private confirmed = false;
  private readonly timer = setInterval(() => this.poll(), EditLock.POLL_MS);
  private readonly onPageHide = () => { if (this.editing) this.sendRelease(this.code); };

  constructor() {
    window.addEventListener('pagehide', this.onPageHide);   // browser tab closed or refreshed
  }

  /** Material on screen ('' = none). Another material gives the previous lock back. */
  setCode(code: string): void {
    if (code === this.code) return;
    this.release();
    this.code = code;
    this.locked = false;
    if (code) this.poll();
  }

  /**
   * The user starts (or goes on) editing. False = another copy is editing it.
   * ownEdits: the page already shows unsaved edits (restored after a browser refresh).
   */
  begin(ownEdits = false): boolean {
    if (this.locked) return false;
    if (this.code && !this.editing) {
      this.editing = true;
      if (ownEdits) this.confirmed = true;
      this.poll();
    }
    return true;
  }

  /** Locked: runs `then` if it still is. (The other copy may have finished since the last look.) */
  recheck(then: () => void): void {
    this.poll().then(() => { if (this.locked) this.zone.run(then); });
  }

  /** Editing ended (saved, reset, other material, page closed). */
  release(): void {
    if (this.editing) this.sendRelease(this.code);
    this.editing = this.confirmed = false;
  }

  ngOnDestroy(): void {
    clearInterval(this.timer);
    window.removeEventListener('pagehide', this.onPageHide);
    this.release();
    this.code = '';
  }

  /** Ask for / renew the lock while editing, else look whether another copy has it. */
  private async poll(): Promise<void> {
    const code = this.code, asked = this.editing;
    if (!code) return;
    const answer = asked
      ? await this.send('item-edit-lock/', { item_code: code, token: this.token })
      : await this.send('item-edit-lock/?' + new URLSearchParams({ item_code: code, token: this.token }));
    if (code !== this.code || (asked && !this.editing)) {
      // editing ended while the request was on its way: it may have taken the lock again
      if (asked && answer && !answer.locked) this.sendRelease(code);
      return;
    }
    if (answer) this.zone.run(() => this.apply(answer, asked));   // in the zone: the screen is refreshed
  }

  private apply(answer: LockAnswer, asked: boolean): void {
    if (answer.locked) {
      this.byMe = answer.by_me;
      this.by = answer.by;
      this.locked = true;
      if (this.editing) {
        this.editing = false;
        this.refused.next({ started: this.confirmed });
      }
      return;
    }
    if (asked) this.confirmed = true;
    if (this.locked) {
      this.locked = false;
      this.freed.next({ started: this.confirmed });
    }
  }

  private sendRelease(code: string): void {
    this.send('item-edit-lock/release/', { item_code: code, token: this.token });
  }

  /** null when the server did not answer as expected. */
  private async send(path: string, body?: object): Promise<LockAnswer | null> {
    const access = this.auth.getAccessToken();
    if (!access) return null;       // logged out: the lock ends by itself
    try {
      const res = await fetch(environment.apiUrl + path, {
        method: body ? 'POST' : 'GET',
        headers: { Authorization: `Bearer ${access}`, 'Content-Type': 'application/json' },
        body: body ? JSON.stringify(body) : undefined,
        keepalive: true,            // still sent while the page is closing
      });
      return res.ok ? await res.json() : null;
    } catch {
      return null;
    }
  }
}
