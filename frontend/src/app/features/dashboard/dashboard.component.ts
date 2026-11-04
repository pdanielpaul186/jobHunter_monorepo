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
    <div class="flex flex-wrap gap-3 justify-between items-start mb-6">
      <div>
        <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Dashboard</h1>
        <p class="text-sm mt-1" style="color:var(--jh-muted)">Your pipeline at a glance — act on top matches, track what fits.</p>
      </div>
      <div class="flex gap-2">
        <button class="inline-flex items-center gap-1 text-sm font-medium px-3 py-2 rounded-xl border hover:opacity-90" style="color:var(--jh-blue); border-color:var(--jh-line); background:var(--jh-card)" (click)="exportExcel()">Export need-to-action (.xlsx)</button>
        <a routerLink="/processes" class="inline-flex items-center gap-1 text-sm font-medium px-3 py-2 rounded-xl border hover:opacity-90" style="color:var(--jh-blue); border-color:var(--jh-line); background:var(--jh-card)">View processes →</a>
      </div>
    </div>

    @if (loadingStats()) {
      <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-6">
        @for (i of [1,2,3,4]; track i) { <div class="jh-card"><div class="jh-skeleton jh-skeleton-text w-1/2 mx-auto"></div><div class="jh-skeleton h-8 mt-3"></div></div> }
      </div>
    } @else {
      <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-6">
        <button class="jh-card jh-stat text-center" (click)="go('/applications','applied')">
          <div class="jh-stat-num">{{ counts().applied }}</div><div class="jh-stat-label">Applied</div>
        </button>
        <button class="jh-card jh-stat text-center" (click)="go('/applications','interview')">
          <div class="jh-stat-num">{{ counts().interview }}</div><div class="jh-stat-label">In interview</div>
        </button>
        <button class="jh-card jh-stat text-center" (click)="go('/applications','offered')">
          <div class="jh-stat-num">{{ counts().offered }}</div><div class="jh-stat-label">Offered</div>
        </button>
        <button class="jh-card jh-stat jh-stat-action text-center" (click)="go('/applications','discovered')">
          <div class="jh-stat-num">{{ counts().discovered }}</div><div class="jh-stat-label">Need action</div>
        </button>
      </div>
    }

    <div class="flex items-baseline justify-between gap-3 mb-2">
      <h2 class="text-lg font-bold" style="color:var(--jh-ink)">Needs your action</h2>
      @if (actionItems().length) { <span class="text-xs px-2 py-1 rounded-full font-semibold" style="background:var(--jh-amber-soft); color:var(--jh-amber)">{{ actionItems().length }} waiting</span> }
    </div>
    <p class="text-sm mb-3" style="color:var(--jh-muted)">Discovered matches — top scoring first. Mark applied once you've sent the application.</p>

    @if (loadingActions()) {
      <div class="grid gap-3 md:grid-cols-3 mb-8">
        @for (i of [1,2,3]; track i) { <div class="jh-card"><div class="jh-skeleton h-5 w-3/4"></div><div class="jh-skeleton h-4 mt-3"></div><div class="jh-skeleton h-8 mt-4 w-28"></div></div> }
      </div>
    } @else if (actionItems().length) {
      <div class="grid gap-3 md:grid-cols-3 mb-8">
        @for (a of actionItems(); track a.id) {
          <div class="jh-card flex flex-col">
            <div class="flex justify-between items-start gap-2">
              <a [routerLink]="['/jobs', a.job?.id]" class="font-semibold leading-tight hover:underline line-clamp-2" style="color:var(--jh-ink)">{{ a.job?.title }}</a>
              @if (a.score !== null && a.score !== undefined) {
                <span class="jh-score shrink-0" [class.jh-score-high]="a.score >= 70" [class.jh-score-mid]="a.score >= 40 && a.score < 70">{{ a.score }}%</span>
              }
            </div>
            <div class="text-sm mt-2 flex items-center gap-1.5 flex-wrap" style="color:var(--jh-gray)">
              <span class="jh-source" [class.jh-source-linkedin]="a.job?.source==='linkedin'" [class.jh-source-naukri]="a.job?.source==='naukri'">{{ a.job?.source }}</span>
              <span class="truncate">{{ a.job?.company }} • {{ a.job?.location }}</span>
            </div>
            @if (a.matched_skills?.length || a.missing_skills?.length) {
              <div class="flex gap-1.5 mt-2 flex-wrap">
                @for (s of (a.matched_skills || []).slice(0,3); track s) { <span class="jh-tag jh-tag-mini jh-tag-green">{{ s }}</span> }
                @for (s of (a.missing_skills || []).slice(0,2); track s) { <span class="jh-tag jh-tag-mini jh-tag-amber">{{ s }}</span> }
              </div>
            }
            <div class="mt-3"><button class="jh-btn-small" (click)="markApplied(a)">Mark applied ✓</button></div>
          </div>
        }
      </div>
    } @else {
      <div class="jh-card mb-8 text-center py-8 border-dashed">
        <div class="text-2xl mb-1">✦</div>
        <p class="font-medium" style="color:var(--jh-ink)">All caught up</p>
        <p class="text-sm" style="color:var(--jh-muted)">No discovered matches waiting. New jobs appear after each scrape.</p>
      </div>
    }

    <div class="flex justify-between items-center mb-2">
      <h2 class="text-lg font-bold" style="color:var(--jh-ink)">Top jobs to review</h2>
      <a routerLink="/review" class="text-sm font-medium hover:underline" style="color:var(--jh-blue)">View all →</a>
    </div>
    <p class="text-sm mb-3" style="color:var(--jh-muted)">Below threshold — best first. Track anything worth pursuing.</p>

    @if (loadingReview()) {
      <div class="grid gap-3 md:grid-cols-3">
        @for (i of [1,2,3,4,5,6]; track i) { <div class="jh-card"><div class="jh-skeleton h-5 w-3/4"></div><div class="jh-skeleton h-4 mt-3"></div><div class="jh-skeleton h-7 mt-4 w-32"></div></div> }
      </div>
    } @else if (reviewTop().length) {
      <div class="grid gap-3 md:grid-cols-3">
        @for (j of reviewTop(); track j.job.id) {
          <div class="jh-card flex flex-col">
            <div class="flex justify-between items-start gap-2">
              <a [routerLink]="['/jobs', j.job.id]" class="font-semibold leading-tight hover:underline line-clamp-2" style="color:var(--jh-ink)">{{ j.job.title }}</a>
              <span class="jh-score shrink-0" [class.jh-score-high]="(j.score?.score||0) >= 70" [class.jh-score-mid]="(j.score?.score||0) >= 40 && (j.score?.score||0) < 70">{{ j.score?.score }}%</span>
            </div>
            <div class="text-sm mt-2 flex items-center gap-1.5 flex-wrap" style="color:var(--jh-gray)">
              <span class="jh-source" [class.jh-source-linkedin]="j.job.source==='linkedin'" [class.jh-source-naukri]="j.job.source==='naukri'">{{ j.job.source }}</span>
              <span class="truncate">{{ j.job.company }} • {{ j.job.location }}</span>
            </div>
            <div class="flex gap-1.5 mt-2 flex-wrap">
              @for (s of (j.score?.matched_skills || []).slice(0,2); track s) { <span class="jh-tag jh-tag-mini jh-tag-green">{{ s }}</span> }
              @for (s of (j.score?.missing_skills || []).slice(0,2); track s) { <span class="jh-tag jh-tag-mini jh-tag-amber">{{ s }}</span> }
            </div>
            <div class="mt-3 flex items-center gap-2">
              <button class="jh-btn-small" (click)="track(j.job.id)" [disabled]="tracked()[j.job.id]">Track → Discovered</button>
              @if (tracked()[j.job.id]) { <span class="text-sm font-medium" style="color:var(--jh-green)">Tracked ✓</span> }
            </div>
          </div>
        }
      </div>
    } @else {
      <div class="jh-card text-center py-8 border-dashed">
        <p class="font-medium" style="color:var(--jh-ink)">Nothing to review</p>
        <p class="text-sm" style="color:var(--jh-muted)">Everything made the cut, or no jobs fetched yet. Trigger a scrape in Processes.</p>
      </div>
    }
  </div>
  `,
})
export class DashboardComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  private router = inject(Router);
  counts = signal({ applied: 0, interview: 0, offered: 0, discovered: 0 });
  actionItems = signal<any[]>([]);
  reviewTop = signal<any[]>([]);
  tracked = signal<Record<string, boolean>>({});
  loadingStats = signal(true);
  loadingActions = signal(true);
  loadingReview = signal(true);

  ngOnInit() { this.load(); }

  go(path: string, status?: string) {
    if (status) this.router.navigate([path], { queryParams: { status } });
    else this.router.navigate([path]);
  }

  load() {
    this.loadingStats.set(true);
    this.http.get<any>(`${APP.apiBase}/users/me/dashboard-stats`).subscribe({
      next: s => {
        const apps = s.applications || {};
        this.counts.set({ applied: apps['applied']||0, interview: apps['interview']||0, offered: apps['offered']||0, discovered: apps['discovered']||0 });
        this.loadingStats.set(false);
      },
      error: () => this.loadingStats.set(false),
    });
    this.loadingActions.set(true);
    this.http.get<any[]>(`${APP.apiBase}/applications/kanban`).subscribe({
      next: k => { this.actionItems.set(((k||[]).find((c:any)=>c.status==='discovered')?.applications||[]).slice(0,6)); this.loadingActions.set(false); },
      error: () => this.loadingActions.set(false),
    });
    this.loadingReview.set(true);
    this.http.get<any>(`${APP.apiBase}/jobs?threshold_met=false&page_size=50`).subscribe({
      next: r => { this.reviewTop.set(((r.jobs||[]).sort((a:any,b:any)=>(b.score?.score||0)-(a.score?.score||0))).slice(0,6)); this.loadingReview.set(false); },
      error: () => this.loadingReview.set(false),
    });
  }

  exportExcel() {
    this.http.get(`${APP.apiBase}/jobs/export?scope=action`, { responseType: 'blob' }).subscribe({
      next: (blob: Blob) => {
        const name = `jobhunter_need_to_action_${new Date().toISOString().slice(0, 10)}.xlsx`;
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = name; a.click();
        URL.revokeObjectURL(url);
        this.toast.success('Export downloaded ✓');
      },
      error: () => this.toast.error('Export failed.'),
    });
  }

  markApplied(a: any) {
    this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: 'applied' }).subscribe({
      next: () => { this.load(); this.toast.success('Marked as applied ✓'); },
      error: () => this.toast.error('Could not mark as applied.'),
    });
  }

  track(jobId: string) {
    if (this.tracked()[jobId]) return;
    this.tracked.update(m => ({ ...m, [jobId]: true }));
    this.http.post(`${APP.apiBase}/applications`, { job_id: jobId }).subscribe({
      next: () => { this.reviewTop.update(list => list.filter(j => j.job.id !== jobId)); this.toast.success('Tracked → Discovered ✓'); },
      error: () => { this.tracked.update(m => { const c={...m}; delete c[jobId]; return c; }); this.toast.error('Could not track this job.'); },
    });
  }
}
