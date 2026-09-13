import { Component, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { Router, RouterOutlet, RouterLink, RouterLinkActive } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { ToastService } from './core/toast.service';
import { AuthService } from './core/auth.service';
import { APP } from './core/constants';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [RouterOutlet, RouterLink, RouterLinkActive, CommonModule],
  template: `
  <nav class="jh-nav">
    <a routerLink="/dashboard" class="brand">🦞 Job Hunter</a>
    <a routerLink="/dashboard" routerLinkActive="jh-nav-active">Dashboard</a>
    <a routerLink="/review" routerLinkActive="jh-nav-active">Review</a>
    <a routerLink="/applications" routerLinkActive="jh-nav-active">Applications</a>
    <a routerLink="/resume" routerLinkActive="jh-nav-active">Resume</a>
    <a routerLink="/processes" routerLinkActive="jh-nav-active">Processes</a>
    <a routerLink="/settings" routerLinkActive="jh-nav-active">Settings</a>
    <span style="flex:1"></span>
    @if (auth.isLoggedIn()) {
      <button class="jh-btn-small" (click)="logout()">Log off</button>
    }
  </nav>
  <router-outlet></router-outlet>
  <div class="jh-toasts">
    @for (t of toast.toasts(); track t.id) {
      <div class="jh-toast jh-toast-{{ t.kind }}" (click)="toast.dismiss(t.id)">
        {{ t.kind === 'success' ? '✓' : t.kind === 'error' ? '✕' : 'ℹ' }} {{ t.text }}
      </div>
    }
  </div>
  `,
})
export class AppComponent {
  toast = inject(ToastService);
  auth = inject(AuthService);
  private http = inject(HttpClient);
  private router = inject(Router);

  logout() {
    this.http.post(`${APP.apiBase}/auth/logout`, {}).subscribe({ next: () => {}, error: () => {} });
    this.auth.logout();
    this.toast.info('Logged off — see you soon.');
    this.router.navigate(['/login']);
  }
}
