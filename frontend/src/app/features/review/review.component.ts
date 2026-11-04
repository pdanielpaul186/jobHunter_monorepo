import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-review',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
  <div class="jh-page">
    <div class="flex flex-wrap gap-3 justify-between items-start mb-1">
      <div>
        <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Review</h1>
        <p class="text-sm mt-1 max-w-2xl" style="color:var(--jh-muted)">Below threshold — skim for false rejects. Same work, different title still matches on skills. Track anything worth pursuing.</p>
      </div>
      <div class="flex gap-2">
        <input class="jh-input !w-56" placeholder="Filter by title/company…" [(ngModel)]="filter" (ngModelChange)="applyFilter()" />
        <select class="jh-input !w-auto" [(ngModel)]="sortDir" (ngModelChange)="applyFilter()"><option value="desc">Best first</option><option value="asc">Lowest first</option></select>
        <button class="jh-btn-ghost !px-3" (click)="exportExcel()" title="Download below-threshold jobs as Excel">Export (.xlsx)</button>
      </div>
    </div>
    <div class="flex items-center gap-2 mb-4 text-xs" style="color:var(--jh-muted)">
      <span>{{ filtered().length }} jobs</span>
      <span>·</span>
      <span>Threshold {{ threshold() }}%</span>
      <button class="underline" (click)="load()">Refresh</button>
    </div>

    @if (loading()) {
      <div class="grid gap-3 md:grid-cols-3">
        @for (i of [1,2,3,4,5,6]; track i) { <div class="jh-card"><div class="jh-skeleton h-5 w-3/4"></div><div class="jh-skeleton h-4 mt-3"></div><div class="jh-skeleton h-7 mt-4 w-32"></div></div> }
      </div>
    } @else if (filtered().length) {
      <div class="grid gap-3 md:grid-cols-3">
        @for (j of paged(); track j.job.id) {
          <div class="jh-card flex flex-col">
            <div class="flex justify-between items-start gap-2">
              <a [routerLink]="['/jobs', j.job.id]" class="font-semibold leading-tight hover:underline line-clamp-2" style="color:var(--jh-ink)">{{ j.job.title }}</a>
              <span class="flex gap-1.5 items-center shrink-0">
                <span class="jh-score" [class.jh-score-high]="(j.score?.score||0) >= 70" [class.jh-score-mid]="(j.score?.score||0) >= 40 && (j.score?.score||0) < 70">{{ j.score?.score }}%</span>
                <button class="w-7 h-7 rounded-full border flex items-center justify-center text-xs hover:opacity-80" style="border-color:var(--jh-line); color:var(--jh-muted)" (click)="dismiss(j.job.id)" title="Dismiss — hide this job">✕</button>
              </span>
            </div>
            <div class="text-sm mt-2 flex items-center gap-1.5 flex-wrap" style="color:var(--jh-gray)">
              <span class="jh-source" [class.jh-source-linkedin]="j.job.source==='linkedin'" [class.jh-source-naukri]="j.job.source==='naukri'">{{ j.job.source }}</span>
              <span class="truncate">{{ j.job.company }} • {{ j.job.location }}</span>
            </div>
            @if (j.job.salary_min || j.job.salary_max) {
              <div class="text-xs mt-1" style="color:var(--jh-muted)">₹ {{ j.job.salary_min || '—' }} – {{ j.job.salary_max || '—' }} @if (j.job.job_type){· {{ j.job.job_type }}}</div>
            }
            <div class="flex gap-1.5 mt-2 flex-wrap">
              @for (s of (j.score?.matched_skills||[]).slice(0,4); track s) { <span class="jh-tag jh-tag-mini jh-tag-green">{{ s }}</span> }
              @for (s of (j.score?.missing_skills||[]).slice(0,2); track s) { <span class="jh-tag jh-tag-mini jh-tag-amber">{{ s }}</span> }
              @if (!(j.score?.matched_skills||[]).length && !(j.score?.missing_skills||[]).length) { <span class="text-xs" style="color:var(--jh-muted)">No skill data</span> }
            </div>
            <div class="mt-3 flex gap-2 items-center flex-wrap">
              <button class="jh-btn-small" (click)="track(j.job.id)" [disabled]="tracked()[j.job.id]">Track → Discovered</button>
              @if (j.job.job_url) { <a [href]="j.job.job_url" target="_blank" class="text-xs underline" style="color:var(--jh-muted)">Open posting →</a> }
              @if (tracked()[j.job.id]) { <span class="text-xs font-medium" style="color:var(--jh-green)">Tracked ✓</span> }
            </div>
          </div>
        }
      </div>
      @if (totalPages() > 1) {
        <div class="flex justify-center gap-2 mt-6">
          <button class="jh-btn-ghost !px-3 !py-1" [disabled]="page()===1" (click)="page.set(page()-1)">‹ Prev</button>
          <span class="text-sm px-3 py-1" style="color:var(--jh-muted)">{{ page() }} / {{ totalPages() }}</span>
          <button class="jh-btn-ghost !px-3 !py-1" [disabled]="page()===totalPages()" (click)="page.set(page()+1)">Next ›</button>
        </div>
      }
    } @else {
      <div class="jh-card text-center py-10 border-dashed">
        <div class="text-2xl mb-2">◎</div>
        <p class="font-semibold" style="color:var(--jh-ink)">Nothing below threshold</p>
        <p class="text-sm" style="color:var(--jh-muted)">Everything made the cut, or no jobs yet. Try lowering threshold in Settings.</p>
      </div>
    }
  </div>
  `,
})
export class ReviewComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  jobs = signal<any[]>([]);
  filtered = signal<any[]>([]);
  tracked = signal<Record<string, boolean>>({});
  loading = signal(true);
  threshold = signal(70);
  filter = '';
  sortDir: 'asc' | 'desc' = 'desc';
  page = signal(1);
  pageSize = 12;

  ngOnInit() { this.load(); }

  load() {
    this.loading.set(true);
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({ next: u => this.threshold.set(u.preferences?.score_threshold ?? 70) });
    this.http.get<any>(`${APP.apiBase}/jobs?threshold_met=false&page_size=50`).subscribe({
      next: r => {
        const sorted = (r.jobs||[]).sort((a:any,b:any)=>(b.score?.score||0)-(a.score?.score||0));
        this.jobs.set(sorted);
        this.applyFilter();
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  applyFilter() {
    let list = [...this.jobs()];
    const q = this.filter.trim().toLowerCase();
    if (q) list = list.filter(j => `${j.job.title} ${j.job.company} ${j.job.location}`.toLowerCase().includes(q));
    list.sort((a:any,b:any) => this.sortDir==='desc' ? (b.score?.score||0)-(a.score?.score||0) : (a.score?.score||0)-(b.score?.score||0));
    this.filtered.set(list);
    this.page.set(1);
  }

  totalPages() { return Math.max(1, Math.ceil(this.filtered().length / this.pageSize)); }
  paged() { const p=this.page(), s=this.pageSize; return this.filtered().slice((p-1)*s, p*s); }

  exportExcel() {
    this.http.get(`${APP.apiBase}/jobs/export?scope=review`, { responseType: 'blob' }).subscribe({
      next: (blob: Blob) => {
        const name = `jobhunter_for_review_${new Date().toISOString().slice(0, 10)}.xlsx`;
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = name; a.click();
        URL.revokeObjectURL(url);
        this.toast.success('Export downloaded ✓');
      },
      error: () => this.toast.error('Export failed.'),
    });
  }

  dismiss(jobId: string) {
    this.http.post(`${APP.apiBase}/jobs/${jobId}/dismiss`, {}).subscribe({
      next: () => { this.jobs.update(l=>l.filter(j=>j.job.id!==jobId)); this.applyFilter(); this.toast.success('Dismissed ✓'); },
      error: () => this.toast.error('Could not dismiss.'),
    });
  }

  track(jobId: string) {
    if (this.tracked()[jobId]) return;
    this.tracked.update(m=>({ ...m, [jobId]: true }));
    this.http.post(`${APP.apiBase}/applications`, { job_id: jobId }).subscribe({
      next: () => { this.jobs.update(l=>l.filter(j=>j.job.id!==jobId)); this.applyFilter(); this.toast.success('Tracked → Discovered ✓'); },
      error: () => { this.tracked.update(m=>{ const c={...m}; delete c[jobId]; return c; }); this.toast.error('Could not track.'); },
    });
  }
}
