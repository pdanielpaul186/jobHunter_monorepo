import { Component, signal, OnInit, OnDestroy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

interface ScraperStatus { source: string; is_frozen: boolean; frozen_until: string | null; success_rate_24h: number; total_runs_24h: number; }
interface RunLog { id: string; source: string; status: string; jobs_found: number; jobs_new: number; error: string | null; started_at: string; completed_at: string | null; }
interface ScrapePlan {
  keywords: string[];
  locations: string[];
  primary_skills: string[];
  uses_primary_anchor: boolean;
  experience_years?: number | null;
  naukri_experience_min?: number | null;
  naukri_experience_max?: number | null;
  fallback_note?: string | null;
}

@Component({
  selector: 'app-processes',
  standalone: true,
  imports: [CommonModule],
  template: `
  <div class="jh-page space-y-4">
    <div class="flex flex-wrap gap-3 justify-between items-start">
      <div>
        <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Processes & Pipeline Health</h1>
        <p class="text-sm" style="color:var(--jh-muted)">Scrapers, schedule, and system — auto-refreshes every {{ refreshMs/1000 }}s.</p>
      </div>
      <div class="flex gap-2 flex-wrap">
        @if (isAdmin()) {
          <button (click)="triggerJobScrape()" [disabled]="loading()" title="LinkedIn then Naukri in one background run">Run job scrape</button>
        } @else {
          <span class="text-sm self-center" style="color:var(--jh-muted)">Scrapes are triggered by the admin account.</span>
        }
        <button class="jh-btn-ghost" (click)="exportExcel()" title="Download full job scan (both sheets) as Excel">Export (.xlsx)</button>
        <button class="jh-btn-ghost" (click)="refresh()">Refresh</button>
      </div>
    </div>

    @if (msg()) { <div class="jh-card text-sm" style="border-left:4px solid var(--jh-blue)">{{ msg() }}</div> }

    <div class="jh-card" style="border-left:4px solid var(--jh-blue)">
      <h3 class="font-bold">Your next scrape</h3>
      @if (scrapePlanState() === 'error') {
        <p class="text-sm mt-2" style="color:var(--jh-red)">Could not load scrape plan. Try Refresh.</p>
      } @else if (scrapePlanState() === 'loading') {
        <p class="text-sm mt-2" style="color:var(--jh-muted)">Loading scrape plan…</p>
      } @else if (scrapePlan(); as p) {
        @if (p.primary_skills?.length) {
          <p class="text-xs mt-1" style="color:var(--jh-muted)">Primary stack: @for (s of p.primary_skills; track s) { <span class="jh-tag jh-tag-mini">{{ s }}</span> }</p>
        }
        @if (p.fallback_note) {
          <p class="text-sm mt-2" style="color:var(--jh-amber)">{{ p.fallback_note }}</p>
        }
        <p class="text-sm mt-2" style="color:var(--jh-gray)"><strong>Keywords:</strong> {{ (p.keywords || []).join(' · ') || '—' }}</p>
        <p class="text-sm mt-1" style="color:var(--jh-gray)"><strong>Locations:</strong> {{ (p.locations || []).join(' · ') || '—' }}</p>
        @if (p.naukri_experience_min != null && p.naukri_experience_max != null) {
          <p class="text-xs mt-2" style="color:var(--jh-muted)">Naukri experience filter: {{ p.naukri_experience_min }}–{{ p.naukri_experience_max }} years (from your profile).</p>
        }
      }
    </div>

    <div class="jh-card" style="border-left:4px solid var(--jh-amber)">
      <h3 class="font-bold">Good to know</h3>
      <ul class="list-disc pl-5 text-sm mt-2 space-y-1" style="color:var(--jh-gray)">
        <li><strong>Run job scrape</strong> runs LinkedIn then Naukri back-to-back (10–25 min total in background).</li>
        <li><strong>FROZEN</strong> sources thaw and retry on their own. Dismissed jobs stay hidden everywhere.</li>
      </ul>
    </div>

    <div class="jh-card">
      <h3 class="font-bold">Usage & confidence</h3>
      @if (usage(); as u) {
        <div class="grid grid-cols-2 md:grid-cols-4 gap-3 text-center mt-3">
          <div><div class="text-2xl font-extrabold" style="color:var(--jh-ink)">{{ u.total_jobs_scored }}</div><div class="text-xs" style="color:var(--jh-muted)">Jobs tracked</div></div>
          <div><div class="text-2xl font-extrabold" style="color:var(--jh-blue)">{{ matchRate() }}%</div><div class="text-xs" style="color:var(--jh-muted)">Clear your bar</div></div>
          <div><div class="text-2xl font-extrabold" style="color:var(--jh-ink)">{{ appliedTotal() }}</div><div class="text-xs" style="color:var(--jh-muted)">Applied → offered</div></div>
          <div><div class="text-2xl font-extrabold" [style.color]="frozenCount() ? 'var(--jh-red)' : 'var(--jh-green)'">{{ frozenCount() }}</div><div class="text-xs" style="color:var(--jh-muted)">Sources frozen</div></div>
        </div>
        <div class="jh-progress !h-2 mt-3"><div class="jh-progress-bar" [style.width.%]="matchRate()"></div></div>
        <p class="text-xs mt-1" style="color:var(--jh-muted)">Match rate = share clearing your threshold. Low? Add skills or lower bar in Settings.</p>
      } @else { <p class="text-sm mt-2" style="color:var(--jh-muted)">Loading usage…</p> }
    </div>

    <div class="grid md:grid-cols-2 gap-4">
      @for (s of statuses(); track s.source) {
        <div class="jh-card">
          <div class="flex justify-between items-start">
            <h3 class="font-bold capitalize" style="color:var(--jh-ink)">{{ s.source }}</h3>
            <span class="text-xs px-2.5 py-1 rounded-full font-bold" [style.background]="s.is_frozen ? 'var(--jh-red-soft)' : 'var(--jh-green-soft)'" [style.color]="s.is_frozen ? 'var(--jh-red)' : 'var(--jh-green)'">{{ s.is_frozen ? 'FROZEN' : 'ACTIVE' }}</span>
          </div>
          @if (s.is_frozen && s.frozen_until) { <p class="text-xs mt-1" style="color:var(--jh-muted)">Thaws {{ utc(s.frozen_until) | date:'medium' }}</p> }
          <p class="text-sm mt-2" style="color:var(--jh-gray)">Success 24h: <strong>{{ (s.success_rate_24h*100) | number:'1.0-0' }}%</strong> ({{ s.total_runs_24h }} runs)</p>
        </div>
      }
    </div>

    <div class="jh-card overflow-hidden">
      <h3 class="font-bold">Recent runs</h3>
      @if (!runs().length) { <p class="text-sm mt-2" style="color:var(--jh-muted)">No runs yet — trigger a scrape above.</p> }
      @else {
        <div class="overflow-auto mt-3 -mx-3">
          <table class="jh-table min-w-[640px]">
            <thead><tr><th>Source</th><th>Status</th><th>Found</th><th>New</th><th>Started</th><th>Error</th></tr></thead>
            <tbody>
              @for (r of runs(); track r.id) {
                <tr>
                  <td class="capitalize">{{ r.source }}</td>
                  <td><span class="text-xs px-2 py-1 rounded-full font-bold capitalize" [style.background]="r.status==='success' ? 'var(--jh-green-soft)' : r.status==='frozen' ? 'var(--jh-red-soft)' : 'var(--jh-amber-soft)'" [style.color]="r.status==='success' ? 'var(--jh-green)' : r.status==='frozen' ? 'var(--jh-red)' : 'var(--jh-amber)'">{{ r.status }}</span></td>
                  <td>{{ r.jobs_found }}</td><td>{{ r.jobs_new }}</td>
                  <td class="text-xs whitespace-nowrap">{{ utc(r.started_at) | date:'short' }}</td>
                  <td class="max-w-[14rem] truncate text-xs" [title]="r.error || ''">{{ r.error || '—' }}</td>
                </tr>
              }
            </tbody>
          </table>
        </div>
      }
    </div>

    <div class="jh-card">
      <h3 class="font-bold">Schedule</h3>
      @if (sched(); as s) {
        @if (s.mode === 'deadline') {
          @for (p of s.plans; track p.deadline_hhmm) {
            <p class="text-sm mt-2" style="color:var(--jh-gray)">Ready by <strong>{{ p.deadline_hhmm }}</strong> daily ({{ tz() }}): starts <strong>{{ utc(p.start) | date:'short' }}</strong> (≈{{ p.total_estimate_secs }}s + {{ p.buffer_secs }}s buffer). @if(p.late_start){<span style="color:var(--jh-amber)">Starts ASAP.</span>}</p>
          }
        } @else {
          <p class="text-sm mt-2" style="color:var(--jh-gray)">
            @if (s.enabled === false) { Schedule paused. }
            @else {
              Your scrape times: <strong>{{ (s.times || []).join(', ') || '—' }}</strong>
              ({{ s.timezone || tz() }}).
              Stored in UTC: <strong>{{ (s.times_utc || []).join(', ') || '—' }}</strong>.
              Change times in Settings.
            }
          </p>
        }
      } @else { <p class="text-sm mt-2" style="color:var(--jh-muted)">Loading schedule…</p> }
    </div>

    <div class="jh-card">
      <h3 class="font-bold">System</h3>
      @if (health(); as h) { <p class="text-sm mt-2" style="color:var(--jh-gray)">API <strong>{{ h.status }}</strong> · DB <strong>{{ h.database }}</strong> · Models <strong>{{ h.ollama }}</strong></p> }
      @else { <p class="text-sm mt-2" style="color:var(--jh-muted)">Loading system…</p> }
    </div>
  </div>

  @if (confirmScrape()) {
    <div class="jh-modal-backdrop" (click)="confirmScrape.set(null)">
      <div class="jh-modal max-w-md" (click)="$event.stopPropagation()">
        <h3 class="font-bold">Bypass cooldown?</h3>
        <p class="text-sm mt-2" style="color:var(--jh-gray)">{{ confirmScrape() }}<br><br>No jobs were fetched last time, so this cooldown can be bypassed. Trigger anyway?</p>
        <div class="flex gap-2 mt-4 justify-end">
          <button class="jh-btn-ghost" (click)="confirmScrape.set(null)">Cancel</button>
          <button (click)="doConfirmScrape()">Trigger anyway</button>
        </div>
      </div>
    </div>
  }
  `,
})
export class ProcessesComponent implements OnInit, OnDestroy {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  statuses = signal<ScraperStatus[]>([]);
  runs = signal<RunLog[]>([]);
  health = signal<any>(null);
  sched = signal<any>(null);
  isAdmin = signal(false);
  usage = signal<any>(null);
  scrapePlan = signal<ScrapePlan | null>(null);
  scrapePlanState = signal<'loading' | 'ok' | 'error'>('loading');
  loading = signal(false);
  msg = signal('');
  confirmScrape = signal<string | null>(null);
  private pendingForce = false;
  refreshMs = APP.processesRefreshMs;
  private timer: any = null;

  ngOnInit() {
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({ next: u => this.isAdmin.set(!!u?.is_admin) });
    this.refresh();
    this.timer = setInterval(() => this.refresh(), this.refreshMs);
  }
  ngOnDestroy() { if (this.timer) clearInterval(this.timer); }

  matchRate(): number { const u=this.usage(); if(!u||!u.total_jobs_scored) return 0; return Math.round((u.above_threshold/u.total_jobs_scored)*100); }
  appliedTotal(): number { const a=this.usage()?.applications||{}; return (a['applied']||0)+(a['interview']||0)+(a['offered']||0); }
  frozenCount(): number { return this.statuses().filter(s=>s.is_frozen).length; }
  tz() { return Intl.DateTimeFormat().resolvedOptions().timeZone; }
  // Backend timestamps are UTC. Strings that already carry an offset pass
  // through; offset-less strings (older rows) are UTC wall-time, so 'Z' is
  // appended — the date pipe then renders the viewer's system-local time.
  utc(v: string | null | undefined): Date | null {
    if (!v) return null;
    const s = String(v).trim().replace(' ', 'T');
    if (/[zZ]$|[+-]\d{2}:?\d{2}$/.test(s)) return new Date(s);
    return new Date(s + 'Z');
  }

  refresh() {
    this.loading.set(true);
    this.http.get<ScraperStatus[]>(`${APP.apiBase}/jobs/scraper/status`).subscribe({ next: s=>this.statuses.set(s) });
    this.http.get<RunLog[]>(`${APP.apiBase}/jobs/scraper/runs?limit=20`).subscribe({ next: r=>this.runs.set(r) });
    this.http.get<any>(`${APP.apiBase}/jobs/scheduler/status`).subscribe({ next: s=>this.sched.set(s) });
    this.http.get<any>(`${APP.apiBase}/users/me/dashboard-stats`).subscribe({ next: u=>this.usage.set(u) });
    this.scrapePlanState.set('loading');
    this.http.get<ScrapePlan>(`${APP.apiBase}/users/me/scrape-plan`).subscribe({
      next: p => {
        this.scrapePlan.set(p);
        this.scrapePlanState.set('ok');
      },
      error: () => {
        this.scrapePlan.set(null);
        this.scrapePlanState.set('error');
      },
    });
    this.http.get<any>(`${APP.apiBase}/health`).subscribe({ next: h=>{ this.health.set(h); this.loading.set(false); }, error: ()=>this.loading.set(false) });
  }

  triggerJobScrape(force = false) {
    const anyFrozen = this.statuses().some(s => s.is_frozen);
    const useForce = force || anyFrozen;
    this.msg.set(`Starting job scrape (LinkedIn → Naukri)…${useForce ? ' (force/thaw)' : ''}`);
    const url = `${APP.apiBase}/jobs/scrape/trigger` + (useForce ? '?force=true' : '');
    this.http.post<{ detail?: string; source?: string }>(url, {}).subscribe({
      next: r => {
        this.msg.set(r.detail || 'Job scrape started — LinkedIn then Naukri.');
        this.toast.success('Job scrape started ✓');
        this.refresh();
        setTimeout(() => this.refresh(), 15000);
        setTimeout(() => this.refresh(), 60000);
      },
      error: err => {
        const detail = err.error?.detail || err.message;
        if (err.status === 429) {
          this.pendingForce = true;
          this.confirmScrape.set(detail);
        } else {
          this.msg.set(`Trigger failed: ${detail}`);
          this.toast.error('Scrape trigger failed.');
        }
      },
    });
  }

  doConfirmScrape() {
    this.confirmScrape.set(null);
    if (this.pendingForce) {
      this.pendingForce = false;
      this.triggerJobScrape(true);
    }
  }

  exportExcel() {
    this.http.get(`${APP.apiBase}/jobs/export?scope=both`, { responseType: 'blob' }).subscribe({
      next: (blob: Blob) => {
        const name = `jobhunter_job_scan_${new Date().toISOString().slice(0, 10)}.xlsx`;
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = name; a.click();
        URL.revokeObjectURL(url);
        this.toast.success('Export downloaded ✓');
      },
      error: () => this.toast.error('Export failed.'),
    });
  }
}
