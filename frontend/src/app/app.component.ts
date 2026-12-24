import { Component, inject, signal, OnInit, HostListener } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterOutlet, RouterLink, NavigationEnd } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { filter } from 'rxjs';
import { ToastService } from './core/toast.service';
import { AuthService } from './core/auth.service';
import { APP } from './core/constants';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, CommonModule],
  template: `
  @if (!auth.isLoggedIn()) {
    <router-outlet></router-outlet>
  } @else {
    <div class="min-h-screen flex bg-[var(--jh-bg)]">
      @if (sidebarOpen()) {
        <div class="fixed inset-0 bg-slate-900/40 backdrop-blur-[1px] z-20 lg:hidden" (click)="sidebarOpen.set(false)"></div>
      }
      <aside [class]="'fixed inset-y-0 left-0 z-30 w-64 flex flex-col border-r transition-transform duration-200 lg:translate-x-0 ' + (sidebarOpen() ? 'translate-x-0' : '-translate-x-full')"
             style="background:var(--jh-card); border-color:var(--jh-line)">
        <div class="h-14 flex items-center gap-2 px-4 border-b shrink-0" style="border-color:var(--jh-line)">
          <div class="w-8 h-8 rounded-lg flex items-center justify-center text-white font-extrabold text-sm" style="background:var(--jh-blue)">JH</div>
          <span class="font-extrabold tracking-tight" style="color:var(--jh-ink)">Job Hunter</span>
          <button class="ml-auto lg:hidden !p-2 !bg-transparent !shadow-none" style="color:var(--jh-muted)" (click)="sidebarOpen.set(false)" aria-label="Close menu">✕</button>
        </div>
        <nav class="flex-1 overflow-y-auto py-3 px-2 space-y-0.5">
          @for (item of navItems; track item.path) {
            <a [routerLink]="item.path"
               (click)="sidebarOpen.set(false)"
               class="flex items-center gap-3 px-3 py-2.5 rounded-xl text-[0.88rem] font-medium no-underline transition-colors"
               style="color:var(--jh-gray)"
               [style.background]="isActive(item.path) ? 'var(--jh-blue)' : 'transparent'"
               [style.color]="isActive(item.path) ? '#fff' : 'var(--jh-gray)'">
              <span class="w-5 text-center text-[1.05rem] leading-none">{{ item.icon }}</span>
              {{ item.label }}
            </a>
          }
        </nav>
        <div class="p-3 border-t" style="border-color:var(--jh-line)">
          <div class="flex items-center gap-3 px-2 py-2">
            <div class="w-8 h-8 rounded-full flex items-center justify-center text-white font-bold text-xs shrink-0" style="background:var(--jh-blue)">{{ initials() }}</div>
            <div class="min-w-0 flex-1">
              <div class="text-sm font-semibold truncate" style="color:var(--jh-ink)">{{ userName() || 'Account' }}</div>
              <div class="text-xs truncate" style="color:var(--jh-muted)">{{ userEmail() || '' }}</div>
            </div>
          </div>
          <button class="jh-btn-ghost w-full mt-2 !text-xs" (click)="logout()">Log off</button>
        </div>
      </aside>

      <div class="flex-1 lg:pl-64 min-w-0 flex flex-col min-h-screen">
        <header class="sticky top-0 z-10 flex items-center gap-2 h-14 px-4 border-b backdrop-blur-md" style="background:color-mix(in srgb, var(--jh-card) 88%, transparent); border-color:var(--jh-line)">
          <button class="lg:hidden !p-2 !bg-transparent !shadow-none text-lg" style="color:var(--jh-ink)" (click)="sidebarOpen.set(!sidebarOpen())" aria-label="Open menu">☰</button>
          <div class="hidden sm:flex items-center gap-2 text-sm" style="color:var(--jh-muted)">
            <span class="font-medium" style="color:var(--jh-ink)">{{ currentTitle() }}</span>
            <span class="opacity-40">·</span>
            <span class="hidden md:inline">Track, tailor, and prep — all in one place.</span>
          </div>
          <span class="flex-1"></span>
          <button class="jh-btn-ghost !p-2 !w-auto" (click)="toggleTheme()" [attr.aria-label]="dark() ? 'Switch to light' : 'Switch to dark'" title="Toggle theme">
            {{ dark() ? '☀︎' : '☾' }}
          </button>
        </header>
        @if (update(); as u) {
          @if (u.update_available && !updateDismissed()) {
            <div class="px-4 py-3 border-b text-sm" style="background:var(--jh-amber-soft); border-color:var(--jh-line); color:var(--jh-ink)">
              <div class="flex flex-wrap gap-2 items-center justify-between">
                <p class="m-0">
                  Update available: running <strong>{{ u.current_version }}</strong>, latest release is <strong>{{ u.latest_version }}</strong>.
                </p>
                <div class="flex gap-2">
                  <button class="!text-xs" (click)="updateOpen.set(true)">{{ isAdmin() ? 'Update now' : 'Details' }}</button>
                  <button class="jh-btn-ghost !text-xs" (click)="dismissUpdate()">Later</button>
                </div>
              </div>
            </div>
          }
        }
        <main class="flex-1 min-w-0">
          <router-outlet></router-outlet>
        </main>
      </div>
    </div>
  }
  @if (updateOpen() && update(); as u) {
    <div class="jh-modal-backdrop" (click)="updateOpen.set(false)">
      <div class="jh-modal max-w-lg" (click)="$event.stopPropagation()">
        <h3 class="font-bold">Update JobHunter</h3>
        <p class="text-sm mt-2" style="color:var(--jh-gray)">
          Current build <strong>{{ u.current_version }}</strong>
          @if (u.latest_version) { → latest <strong>{{ u.latest_version }}</strong> }
        </p>
        <p class="text-sm mt-2" style="color:var(--jh-gray)">{{ u.self_update_hint }}</p>
        @if (progress(); as p) {
          @if (p.state && p.state !== 'idle') {
            <p class="text-sm mt-3" style="color:var(--jh-ink)"><strong>{{ p.state }}</strong> — {{ p.message }}</p>
          }
        }
        @if (updateError()) {
          <p class="text-sm mt-3" style="color:#b91c1c">{{ updateError() }}</p>
        }
        @if (!isAdmin()) {
          <p class="text-sm mt-3" style="color:var(--jh-gray)">An admin needs to install this update.</p>
        }
        @if (isAdmin() && !u.self_update_supported) {
          <p class="text-sm mt-3" style="color:var(--jh-gray)">Automatic update is not ready yet. Rebuild with <code>docker compose --profile update build updater</code> and recreate the backend so it can reach Docker.</p>
        }
        @if (u.release_url) {
          <p class="text-xs mt-3"><a [href]="u.release_url" target="_blank" rel="noopener noreferrer">Open release notes</a></p>
        }
        <div class="flex gap-2 mt-4 justify-end">
          <button class="jh-btn-ghost" (click)="checkUpdates()" [disabled]="updating()">Recheck</button>
          @if (isAdmin()) {
            <button (click)="applyUpdate()" [disabled]="updating() || !u.self_update_supported">
              {{ updating() ? 'Updating…' : 'Update now' }}
            </button>
          }
          <button class="jh-btn-ghost" (click)="updateOpen.set(false)" [disabled]="updating()">Close</button>
        </div>
      </div>
    </div>
  }

  @if (!auth.isLoggedIn()) {
    <div class="jh-toasts">
      @for (t of toast.toasts(); track t.id) {
        <div class="jh-toast jh-toast-{{ t.kind }}" (click)="toast.dismiss(t.id)">
          {{ t.kind === 'success' ? '✓' : t.kind === 'error' ? '✕' : 'ℹ' }} {{ t.text }}
        </div>
      }
    </div>
  } @else {
    <div class="jh-toasts">
      @for (t of toast.toasts(); track t.id) {
        <div class="jh-toast jh-toast-{{ t.kind }}" (click)="toast.dismiss(t.id)">
          {{ t.kind === 'success' ? '✓' : t.kind === 'error' ? '✕' : 'ℹ' }} {{ t.text }}
        </div>
      }
    </div>
  }
  `,
})
export class AppComponent implements OnInit {
  toast = inject(ToastService);
  auth = inject(AuthService);
  private http = inject(HttpClient);
  private router = inject(Router);

  sidebarOpen = signal(false);
  dark = signal(false);
  userName = signal<string | null>(null);
  userEmail = signal<string | null>(null);
  currentTitle = signal('Dashboard');
  update = signal<any>(null);
  updateOpen = signal(false);
  updateDismissed = signal(false);
  isAdmin = signal(false);
  updating = signal(false);
  progress = signal<any>(null);
  updateError = signal<string | null>(null);
  private progressTimer: ReturnType<typeof setInterval> | null = null;

  navItems = [
    { label: 'Dashboard', path: '/dashboard', icon: '◧', exact: false },
    { label: 'Review', path: '/review', icon: '◎', exact: false },
    { label: 'Applications', path: '/applications', icon: '▭', exact: false },
    { label: 'Resume', path: '/resume', icon: '≡', exact: false },
    { label: 'Processes', path: '/processes', icon: '⚙', exact: false },
    { label: 'Settings', path: '/settings', icon: '⬡', exact: false },
  ];

  private titleMap: Record<string, string> = {
    '/dashboard': 'Dashboard',
    '/review': 'Review',
    '/applications': 'Applications',
    '/resume': 'Resume',
    '/processes': 'Processes',
    '/settings': 'Settings',
  };

  ngOnInit() {
    const saved = localStorage.getItem('jh-theme');
    const prefersDark = window.matchMedia?.('(prefers-color-scheme: dark)').matches;
    const isDark = saved ? saved === 'dark' : !!prefersDark;
    this.dark.set(isDark);
    document.documentElement.classList.toggle('dark', isDark);
    this.syncTitle(this.router.url);
    this.router.events.pipe(filter(e => e instanceof NavigationEnd)).subscribe((e: any) => {
      this.syncTitle(e.urlAfterRedirects || e.url);
      if (this.auth.isLoggedIn() && !this.update()) this.checkUpdates();
    });
    if (this.auth.isLoggedIn()) {
      this.loadUser();
      this.checkUpdates();
    }
  }

  @HostListener('window:resize')
  onResize() {
    if (window.innerWidth >= 1024) this.sidebarOpen.set(false);
  }

  isActive(path: string): boolean {
    const url = this.router.url.split('?')[0];
    if (path === '/dashboard') return url === '/dashboard' || url === '/';
    return url.startsWith(path);
  }

  syncTitle(url: string) {
    const base = '/' + (url.split('?')[0].split('/').slice(1, 2).join('/') || '');
    this.currentTitle.set(this.titleMap[base] || 'Job Hunter');
    if (url.startsWith('/jobs/')) this.currentTitle.set('Job detail');
    if (url.startsWith('/prep/')) this.currentTitle.set('Interview prep');
    if (url.startsWith('/extraction/')) this.currentTitle.set('Resume extraction');
  }

  initials(): string {
    const n = this.userName() || this.userEmail() || 'JH';
    const parts = n.trim().split(/\s+/).filter(Boolean);
    if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
    return n.slice(0, 2).toUpperCase();
  }

  loadUser() {
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({
      next: v => {
        this.userName.set(v?.name || null);
        this.userEmail.set(v?.email || null);
        this.isAdmin.set(!!v?.is_admin);
      },
      error: () => {},
    });
  }

  checkUpdates() {
    this.http.get<any>(`${APP.apiBase}/updates/status`).subscribe({
      next: u => {
        this.update.set(u);
        const dismissed = localStorage.getItem('jh_update_dismissed');
        this.updateDismissed.set(!!u?.latest_version && dismissed === u.latest_version);
        if (u?.update_available && dismissed !== u.latest_version) {
          this.toast.info(`Update available: ${u.latest_version}`);
        }
      },
      error: () => {},
    });
  }

  dismissUpdate() {
    const latest = this.update()?.latest_version;
    if (latest) localStorage.setItem('jh_update_dismissed', latest);
    this.updateDismissed.set(true);
  }

  applyUpdate() {
    if (!this.isAdmin() || this.updating()) return;
    this.updateError.set(null);
    this.updating.set(true);
    this.http.post<any>(`${APP.apiBase}/updates/apply`, {}).subscribe({
      next: () => {
        this.toast.info('Update started. The current app stays up until the new build is healthy.');
        this.startProgressPoll();
      },
      error: err => {
        this.updating.set(false);
        this.updateError.set(err?.error?.detail || 'Could not start the update.');
      },
    });
  }

  startProgressPoll() {
    this.stopProgressPoll();
    this.progressTimer = setInterval(() => this.pollProgress(), 2000);
    this.pollProgress();
  }

  stopProgressPoll() {
    if (this.progressTimer) {
      clearInterval(this.progressTimer);
      this.progressTimer = null;
    }
  }

  pollProgress() {
    this.http.get<any>(`${APP.apiBase}/updates/progress`).subscribe({
      next: p => {
        this.progress.set(p);
        if (p?.state === 'completed') {
          this.stopProgressPoll();
          this.toast.success('Update complete. Reloading…');
          setTimeout(() => window.location.reload(), 1200);
        } else if (p?.state === 'failed') {
          this.stopProgressPoll();
          this.updating.set(false);
          this.updateError.set(p?.message || 'Update failed. The previous app is still running.');
        }
      },
      error: () => {
        this.progress.set({
          state: 'cutting_over',
          message: 'App containers are restarting. Waiting for the new build…',
        });
      },
    });
  }

  toggleTheme() {
    const next = !this.dark();
    this.dark.set(next);
    document.documentElement.classList.toggle('dark', next);
    localStorage.setItem('jh-theme', next ? 'dark' : 'light');
  }

  logout() {
    this.http.post(`${APP.apiBase}/auth/logout`, {}).subscribe({ next: () => {}, error: () => {} });
    this.auth.logout();
    this.update.set(null);
    this.updateOpen.set(false);
    this.stopProgressPoll();
    this.updating.set(false);
    this.isAdmin.set(false);
    this.toast.info('Logged off — see you soon.');
    this.router.navigate(['/login']);
  }
}
