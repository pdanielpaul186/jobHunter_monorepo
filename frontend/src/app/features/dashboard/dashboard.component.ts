import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { Router, RouterLink } from '@angular/router';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-dashboard',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
  <div class="jh-page">
    <div class="flex justify-between items-center mb-4">
      <h1 class="text-2xl font-bold">Dashboard</h1>
      <a routerLink="/processes" class="text-blue-600 underline">View processes →</a>
    </div>

    <div class="grid gap-3 md:grid-cols-4 mb-4">
      <div class="jh-card jh-stat" (click)="go('/applications')" title="Open board">
        <div class="jh-stat-num">{{ counts().applied }}</div>
        <div class="jh-stat-label">Applied</div>
      </div>
      <div class="jh-card jh-stat" (click)="go('/applications')" title="Open board">
        <div class="jh-stat-num">{{ counts().interview }}</div>
        <div class="jh-stat-label">In interview</div>
      </div>
      <div class="jh-card jh-stat" (click)="go('/applications')" title="Open board">
        <div class="jh-stat-num">{{ counts().offered }}</div>
        <div class="jh-stat-label">Offered</div>
      </div>
      <div class="jh-card jh-stat jh-stat-action" (click)="go('/applications')" title="Needs your action">
        <div class="jh-stat-num">{{ counts().discovered }}</div>
        <div class="jh-stat-label">Need action</div>
      </div>
    </div>

    @if (actionItems().length) {
      <h2 class="text-2xl font-bold mb-2">Needs your action</h2>
      <p class="text-sm text-gray-500 mb-2">Discovered matches waiting for an apply decision.</p>
      <div class="grid gap-3 md:grid-cols-3 mb-4">
        @for (a of actionItems(); track a.id) {
          <div class="jh-card">
            <div class="flex justify-between items-center">
              <a [routerLink]="['/jobs', a.job?.id]" class="font-semibold">{{ a.job?.title }}</a>
              @if (a.score !== null && a.score !== undefined) { <span class="jh-score jh-score-high">{{ a.score }}%</span> }
            </div>
            <div class="text-sm text-gray-600 mt-1"><span class="jh-source jh-source-{{ a.job?.source }}">{{ a.job?.source }}</span> {{ a.job?.company }} • {{ a.job?.location }}</div>
            <div class="mt-2"><button class="jh-btn-small jh-btn-go" (click)="markApplied(a)">Mark applied ✓</button></div>
          </div>
        }
      </div>
    }

    <div class="flex justify-between items-center mb-2">
      <h2 class="text-2xl font-bold">Top jobs to review</h2>
      <a routerLink="/review" class="text-blue-600 underline text-sm">View all →</a>
    </div>
    <p class="text-sm text-gray-500 mb-2">Below threshold, best first — track anything worth pursuing into Discovered.</p>
    <div class="grid gap-3 md:grid-cols-3">
      @for (j of reviewTop(); track j.job.id) {
        <div class="jh-card">
          <div class="flex justify-between items-center">
            <a [routerLink]="['/jobs', j.job.id]" class="font-semibold">{{ j.job.title }}</a>
            <span class="jh-score">{{ j.score?.score }}%</span>
          </div>
          <div class="text-sm text-gray-600 mt-1"><span class="jh-source jh-source-{{ j.job.source }}">{{ j.job.source }}</span> {{ j.job.company }} • {{ j.job.location }}</div>
          <div class="mt-2"><button class="jh-btn-small jh-btn-go" (click)="track(j.job.id)">Track → Discovered</button>
          @if (tracked()[j.job.id]) { <span class="text-green-600 text-sm ml-2">Tracked ✓</span> }</div>
        </div>
      } @empty {
        <p class="text-gray-500">Nothing to review — everything made the cut, or no jobs yet.</p>
      }
    </div>
  </div>
  `,
})
export class DashboardComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  counts = signal({ applied: 0, interview: 0, offered: 0, discovered: 0 });
  actionItems = signal<any[]>([]);
  reviewTop = signal<any[]>([]);
  tracked = signal<Record<string, boolean>>({});

  private router = inject(Router);

  ngOnInit() { this.load(); }

  go(path: string) { this.router.navigate([path]); }

  load() {
    this.http.get<any>(`${APP.apiBase}/users/me/dashboard-stats`).subscribe({ next: s => {
      const apps = s.applications || {};
      this.counts.set({
        applied: apps['applied'] || 0,
        interview: apps['interview'] || 0,
        offered: apps['offered'] || 0,
        discovered: apps['discovered'] || 0,
      });
    }});
    this.http.get<any[]>(`${APP.apiBase}/applications/kanban`).subscribe({ next: k => {
      const col = (k || []).find((c: any) => c.status === 'discovered');
      this.actionItems.set((col?.applications || []).slice(0, 6));
    }});
    this.http.get<any>(`${APP.apiBase}/jobs?threshold_met=false&page_size=50`).subscribe({ next: r => {
      const sorted = (r.jobs || []).sort((a: any, b: any) => (b.score?.score || 0) - (a.score?.score || 0));
      this.reviewTop.set(sorted.slice(0, 6));
    }});
  }

  markApplied(a: any) {
    this.toast.info(`Marking "${a.job?.title}" as applied…`);
    this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: 'applied' }).subscribe({
      next: () => { this.load(); this.toast.success('Marked as applied ✓'); },
      error: () => this.toast.error('Could not mark as applied.'),
    });
  }

  track(jobId: string) {
    this.http.post(`${APP.apiBase}/applications`, { job_id: jobId }).subscribe({
      next: () => {
        this.reviewTop.update(list => list.filter(j => j.job.id !== jobId));
        this.toast.success('Tracked → Discovered ✓');
      },
      error: () => this.toast.error('Could not track this job.'),
    });
  }
}
