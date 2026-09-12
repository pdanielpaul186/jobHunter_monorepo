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
      <mat-card-header><mat-card-title>⚠ Before you trigger — please note</mat-card-title></mat-card-header>
      <mat-card-content class="text-sm">
        <ul style="margin:0;padding-left:1.1rem;display:grid;gap:0.35rem">
          <li>A full run takes <strong>10–25 min</strong> (LinkedIn detail pages + Naukri stealth browser). It runs in the background — watch Recent Runs below, no need to wait.</li>
          <li>Scrapers are polite by design (rate limits + human-like delays). Hammering manual triggers risks a <strong>temporary freeze</strong> — frozen sources auto-retry later.</li>
          <li><strong>Naukri may show FROZEN</strong> (Akamai bot-wall). The stealth browser usually passes; if blocked, it thaws and retries on its own.</li>
          <li>Only listings from the <strong>past 3 days</strong> in your locations are kept; duplicates collapse automatically.</li>
          <li>Already-applied reposts raise a <strong>⚠ warning</strong> on the board — you decide re-apply vs hide.</li>
          <li>Dismissed jobs vanish <strong>everywhere</strong> (feeds, board, detail). Restore via API only.</li>
          <li>Digest email sends when the run finishes (SMTP must be configured, else check logs).</li>
        </ul>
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
        <pre class="text-xs bg-gray-50 p-2 rounded overflow-auto">{{ health() | json }}</pre>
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
  loading = signal(false);

  ngOnInit() { this.refresh(); }

  tz() { return Intl.DateTimeFormat().resolvedOptions().timeZone; }

  msg = signal('');

  refresh() {
    this.loading.set(true);
    this.http.get<ScraperStatus[]>(`${APP.apiBase}/jobs/scraper/status`).subscribe({ next: s => this.statuses.set(s), error: () => {} });
    this.http.get<RunLog[]>(`${APP.apiBase}/jobs/scraper/runs?limit=20`).subscribe({ next: r => this.runs.set(r), error: () => {} });
    this.http.get<any>(`${APP.apiBase}/jobs/scheduler/status`).subscribe({ next: s => this.sched.set(s), error: () => {} });
    this.http.get<any>(`${APP.apiBase}/health`).subscribe({ next: h => { this.health.set(h); this.loading.set(false); }, error: () => this.loading.set(false) });
  }

  triggerScrape(source: string) {
    this.msg.set(`Starting ${source} scrape…`);
    this.http.post<any>(`${APP.apiBase}/jobs/scrape/trigger?source=${source}`, {}).subscribe({
      next: r => {
        this.msg.set(r.detail || `${source} scrape started.`);
        this.toast.success(`${source} scrape started ✓`);
        this.refresh();
        setTimeout(() => this.refresh(), 15000);
        setTimeout(() => this.refresh(), 60000);
      },
      error: err => { this.msg.set(`Trigger failed: ${err.error?.detail || err.message}`); this.toast.error('Scrape trigger failed.'); },
    });
  }
}
