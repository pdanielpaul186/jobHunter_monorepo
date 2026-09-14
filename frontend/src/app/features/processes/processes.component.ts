import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { MatCardModule } from '@angular/material/card';
import { MatButtonModule } from '@angular/material/button';
import { MatChipsModule } from '@angular/material/chips';
import { MatProgressSpinnerModule } from '@angular/material/progress-spinner';
import { RouterLink } from '@angular/router';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

interface ScraperStatus { source: string; is_frozen: boolean; frozen_until: string | null; success_rate_24h: number; total_runs_24h: number; }
interface RunLog { id: string; source: string; status: string; jobs_found: number; jobs_new: number; error: string | null; started_at: string; completed_at: string | null; }

@Component({
  selector: 'app-processes',
  standalone: true,
  imports: [CommonModule, MatCardModule, MatButtonModule, MatChipsModule, MatProgressSpinnerModule, RouterLink],
  template: `
  <div class="p-4 grid gap-4">
    <div class="flex items-center justify-between">
      <h1 class="text-2xl font-bold">Processes & Pipeline Health</h1>
      <div class="flex gap-2">
        <button mat-raised-button color="primary" (click)="triggerScrape('linkedin')" [disabled]="loading()">Trigger LinkedIn</button>
        <button mat-raised-button color="accent" (click)="triggerScrape('naukri')" [disabled]="loading()">Trigger Naukri</button>
        <button mat-button (click)="refresh()">Refresh</button>
      </div>
    </div>

    @if (loading()) { <mat-spinner diameter="32"></mat-spinner> }
    @if (msg()) { <p class="text-sm">{{ msg() }}</p> }

    <mat-card style="border-left:4px solid var(--jh-amber)">
      <mat-card-header><mat-card-title>Good to know</mat-card-title></mat-card-header>
      <mat-card-content class="text-sm">
        <ul style="margin:0;padding-left:1.1rem;display:grid;gap:0.35rem">
          <li>Runs take <strong>10–25 min in the background</strong> — trigger and carry on; the digest email arrives when done.</li>
          <li>A <strong>FROZEN</strong> source thaws and retries on its own. Dismissed jobs stay hidden everywhere.</li>
        </ul>
      </mat-card-content>
    </mat-card>

    <mat-card>
      <mat-card-header><mat-card-title>Usage & confidence</mat-card-title></mat-card-header>
      <mat-card-content>
        @if (usage(); as u) {
          <div class="grid md:grid-cols-4 gap-3 text-center">
            <div><div class="text-2xl font-bold">{{ u.total_jobs_scored }}</div><div class="text-sm text-gray-500">Jobs tracked</div></div>
            <div><div class="text-2xl font-bold">{{ matchRate() }}%</div><div class="text-sm text-gray-500">Clear your bar</div></div>
            <div><div class="text-2xl font-bold">{{ appliedTotal() }}</div><div class="text-sm text-gray-500">Applied → offered</div></div>
            <div><div class="text-2xl font-bold">{{ frozenCount() }}</div><div class="text-sm text-gray-500">Sources frozen</div></div>
          </div>
          <div class="mt-2"><div class="jh-progress" style="height:0.6rem"><div class="jh-progress-bar" [style.width.%]="matchRate()"></div></div>
          <p class="text-xs text-gray-500 mt-1">Match rate = share of tracked jobs clearing your threshold. Low? Add skills or lower the bar in Settings.</p></div>
        } @else { <p class="text-sm text-gray-500">Loading usage…</p> }
      </mat-card-content>
    </mat-card>

    <div class="grid md:grid-cols-2 gap-4">
      @for (s of statuses(); track s.source) {
        <mat-card>
          <mat-card-header>
            <mat-card-title class="capitalize">{{ s.source }}</mat-card-title>
            <mat-card-subtitle>
              <mat-chip [color]="s.is_frozen ? 'warn' : 'primary'" selected>{{ s.is_frozen ? 'FROZEN' : 'ACTIVE' }}</mat-chip>
              @if (s.is_frozen && s.frozen_until) { <span> until {{ s.frozen_until | date:'short' }}</span> }
            </mat-card-subtitle>
          </mat-card-header>
          <mat-card-content>
            <p>Success 24h: {{ (s.success_rate_24h * 100) | number:'1.0-0' }}% ({{ s.total_runs_24h }} runs)</p>
          </mat-card-content>
        </mat-card>
      }
    </div>

    <mat-card>
      <mat-card-header><mat-card-title>Recent Runs (no log diving needed)</mat-card-title></mat-card-header>
      <mat-card-content>
        @if (!runs().length) { <p class="text-sm text-gray-500">No runs yet — trigger a scrape above.</p> }
        <table class="w-full text-sm">
          <thead><tr class="text-left border-b"><th>Source</th><th>Status</th><th>Found</th><th>New</th><th>Started</th><th>Error</th></tr></thead>
          <tbody>
            @for (r of runs(); track r.id) {
              <tr class="border-b">
                <td class="capitalize">{{ r.source }}</td>
                <td><mat-chip [color]="r.status==='success'?'primary':r.status==='frozen'?'warn':'accent'" selected>{{ r.status }}</mat-chip></td>
                <td>{{ r.jobs_found }}</td>
                <td>{{ r.jobs_new }}</td>
                <td>{{ r.started_at | date:'short' }}</td>
                <td class="max-w-xs truncate" [title]="r.error || ''">{{ r.error || '—' }}</td>
              </tr>
            }
          </tbody>
        </table>
      </mat-card-content>
    </mat-card>

    <mat-card>
      <mat-card-header><mat-card-title>Schedule</mat-card-title></mat-card-header>
      <mat-card-content>
        @if (sched(); as s) {
          @if (s.mode === 'deadline') {
            @for (p of s.plans; track p.deadline_hhmm) {
              <p class="text-sm">Ready by <strong>{{ p.deadline_hhmm }}</strong> daily ({{ tz() }}):
                starts <strong>{{ p.start | date:'short' }}</strong>
                (≈{{ p.total_estimate_secs }}s work + {{ p.buffer_secs }}s buffer).
                @if (p.late_start) { <span class="text-amber-600">Starts ASAP.</span> }
              </p>
            }
          } @else {
            <p class="text-sm">Cron mode — runs at hours: <strong>{{ s.cron_hours }}</strong>. Set SCRAPE_DEADLINE (HH:MM, comma-separated) to switch to ready-by scheduling.</p>
          }
        } @else { <p class="text-sm text-gray-500">Loading schedule…</p> }
      </mat-card-content>
    </mat-card>

    <mat-card>
      <mat-card-header><mat-card-title>System</mat-card-title></mat-card-header>
      <mat-card-content>
        @if (health(); as h) {
          <p class="text-sm">API <strong>{{ h.status }}</strong> · Database <strong>{{ h.database }}</strong> · Models <strong>{{ h.ollama }}</strong></p>
        } @else { <p class="text-sm text-gray-500">Loading system…</p> }
      </mat-card-content>
    </mat-card>
  </div>
  `,
})
export class ProcessesComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  statuses = signal<ScraperStatus[]>([]);
  runs = signal<RunLog[]>([]);
  health = signal<any>(null);
  sched = signal<any>(null);
  usage = signal<any>(null);
  loading = signal(false);

  ngOnInit() { this.refresh(); }

  matchRate(): number {
    const u = this.usage();
    if (!u || !u.total_jobs_scored) return 0;
    return Math.round((u.above_threshold / u.total_jobs_scored) * 100);
  }
  appliedTotal(): number {
    const apps = this.usage()?.applications || {};
    return (apps['applied'] || 0) + (apps['interview'] || 0) + (apps['offered'] || 0);
  }
  frozenCount(): number {
    return this.statuses().filter(s => s.is_frozen).length;
  }

  tz() { return Intl.DateTimeFormat().resolvedOptions().timeZone; }

  msg = signal('');

  refresh() {
    this.loading.set(true);
    this.http.get<ScraperStatus[]>(`${APP.apiBase}/jobs/scraper/status`).subscribe({ next: s => this.statuses.set(s), error: () => {} });
    this.http.get<RunLog[]>(`${APP.apiBase}/jobs/scraper/runs?limit=20`).subscribe({ next: r => this.runs.set(r), error: () => {} });
    this.http.get<any>(`${APP.apiBase}/jobs/scheduler/status`).subscribe({ next: s => this.sched.set(s), error: () => {} });
    this.http.get<any>(`${APP.apiBase}/users/me/dashboard-stats`).subscribe({ next: u => this.usage.set(u), error: () => {} });
    this.http.get<any>(`${APP.apiBase}/health`).subscribe({ next: h => { this.health.set(h); this.loading.set(false); }, error: () => this.loading.set(false) });
  }

  triggerScrape(source: string, force = false) {
    this.msg.set(`Starting ${source} scrape…`);
    const url = `${APP.apiBase}/jobs/scrape/trigger?source=${source}` + (force ? '&force=true' : '');
    this.http.post<any>(url, {}).subscribe({
      next: r => {
        this.msg.set(r.detail || `${source} scrape started.`);
        this.toast.success(`${source} scrape started ✓`);
        this.refresh();
        setTimeout(() => this.refresh(), 15000);
        setTimeout(() => this.refresh(), 60000);
      },
      error: err => {
        const status = err.status;
        const detail = err.error?.detail || err.message;
        if (status === 429) {
          this.msg.set(detail);
          if (confirm(`${detail}\n\nNo jobs were fetched last time, so this cooldown can be bypassed. Trigger anyway?`)) {
            this.triggerScrape(source, true);
          }
        } else {
          this.msg.set(`Trigger failed: ${detail}`);
          this.toast.error('Scrape trigger failed.');
        }
      },
    });
  }
}
