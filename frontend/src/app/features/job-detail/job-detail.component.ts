import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule, Location } from '@angular/common';
import { ActivatedRoute, Router } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-job-detail',
  standalone: true,
  imports: [CommonModule],
  template: `
  <div class="jh-page max-w-3xl">
    <button type="button" class="jh-btn-ghost jh-review-tool-btn !px-3 !py-1.5 text-sm mb-4" (click)="back()">← Back</button>
    @if (loading()) {
      <div class="jh-card"><div class="jh-skeleton h-6 w-2/3"></div><div class="jh-skeleton h-4 mt-3"></div><div class="jh-skeleton h-24 mt-4"></div></div>
    } @else if (job()) {
      <div class="jh-card mb-4">
        <div class="flex flex-wrap gap-2 justify-between items-start">
          <div class="min-w-0 flex-1">
            <h1 class="text-xl font-extrabold leading-tight" style="color:var(--jh-ink)">{{ job().title }}</h1>
            <div class="flex flex-wrap items-center gap-2 mt-2 text-sm" style="color:var(--jh-gray)">
              <span class="jh-source" [class.jh-source-linkedin]="job().source==='linkedin'" [class.jh-source-naukri]="job().source==='naukri'">{{ job().source }}</span>
              <span>{{ job().company }} • {{ job().location }}</span>
              @if (job().job_type) { <span>· {{ job().job_type }}</span> }
              @if (job().posted_at) { <span>· {{ job().posted_at | date:'mediumDate' }}</span> }
            </div>
            @if (job().salary_min || job().salary_max) {
              <div class="text-sm mt-1 font-medium" style="color:var(--jh-ink)">₹ {{ job().salary_min || '—' }} – {{ job().salary_max || '—' }} per annum</div>
            }
          </div>
          @if (score() !== null) {
            <div class="text-right shrink-0">
              <div class="jh-score text-base px-3 py-1" [class.jh-score-high]="score()! >= 70" [class.jh-score-mid]="score()! >= 40 && score()! < 70">{{ score() }}% match</div>
              <div class="text-xs mt-1" style="color:var(--jh-muted)">{{ matched().length }} of {{ matched().length + missing().length }} skills</div>
            </div>
          }
        </div>
        @if (languagePass()) {
          <div class="mt-3"><span class="jh-tag jh-tag-primary">Passed on language: {{ languagesMatched().join(', ') }}</span></div>
        }
        @if (job().job_url) {
          <a [href]="job().job_url" target="_blank" rel="noopener noreferrer" class="inline-flex mt-3 text-sm font-medium underline" style="color:var(--jh-blue)">Open original posting →</a>
        }
      </div>

      @if (score() !== null) {
        <div class="grid md:grid-cols-2 gap-4 mb-4">
          <div class="jh-card">
            <h3 class="font-semibold mb-2 flex items-center gap-2">Matching skills <span class="jh-tag jh-tag-mini jh-tag-green">{{ matched().length }}</span></h3>
            <div class="flex gap-1.5 flex-wrap">
              @for (s of matched(); track s) { <span class="jh-tag">{{ s }}</span> }
              @empty { <span class="text-sm" style="color:var(--jh-muted)">None yet.</span> }
            </div>
          </div>
          <div class="jh-card">
            <h3 class="font-semibold mb-2 flex items-center gap-2">Missing skills <span class="jh-tag jh-tag-mini jh-tag-amber">{{ missing().length }}</span></h3>
            <div class="flex gap-1.5 flex-wrap">
              @for (s of missing(); track s) { <span class="jh-tag jh-tag-amber">{{ s }}</span> }
              @empty { <span class="text-sm" style="color:var(--jh-muted)">None — full match.</span> }
            </div>
          </div>
        </div>
      }

      <div class="jh-card mb-4">
        <h3 class="font-semibold mb-2">Description</h3>
        <p class="text-sm leading-relaxed" style="white-space:pre-wrap; color:var(--jh-gray)">{{ job().description || '—' }}</p>
        @if (job().requirements) {
          <h3 class="font-semibold mt-4 mb-2">Requirements</h3>
          <p class="text-sm leading-relaxed" style="white-space:pre-wrap; color:var(--jh-gray)">{{ job().requirements }}</p>
        }
        @if (job().skills_required?.length) {
          <p class="text-xs mt-3" style="color:var(--jh-muted)">Tags from the job posting (not your scrape keywords).</p>
          <div class="flex gap-1.5 mt-1 flex-wrap">
            @for (s of job().skills_required; track s) { <span class="jh-tag jh-tag-mini">{{ s }}</span> }
          </div>
        }
      </div>

      <div class="grid gap-2 max-w-2xl" [ngClass]="canMarkApplied() ? 'grid-cols-1 sm:grid-cols-3' : 'grid-cols-1 sm:grid-cols-2'">
        <button type="button" class="jh-btn-bar jh-btn-primary" (click)="track()" [disabled]="tracked() || applying()">{{ tracked() ? 'Tracked ✓' : 'Track this job' }}</button>
        @if (canMarkApplied()) {
          <button
            type="button"
            class="jh-btn-bar jh-btn-primary"
            (click)="markApplied()"
            [disabled]="applicationStatus() === 'applied' || applying()"
          >
            {{ applicationStatus() === 'applied' ? 'Applied ✓' : 'Mark applied ✓' }}
          </button>
        }
        <button type="button" class="jh-btn-bar jh-btn-danger" (click)="dismiss()" [disabled]="applying()">Dismiss ✕</button>
      </div>
      @if (msg()) { <p class="text-sm mt-3" style="color:var(--jh-muted)">{{ msg() }}</p> }
    } @else {
      <div class="jh-card text-center py-10"><p style="color:var(--jh-muted)">Job not found or dismissed.</p><button class="mt-3 jh-btn-ghost" (click)="back()">Go back</button></div>
    }
  </div>
  `,
})
export class JobDetailComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private location = inject(Location);
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  job = signal<any>(null);
  score = signal<number | null>(null);
  matched = signal<string[]>([]);
  missing = signal<string[]>([]);
  languagesMatched = signal<string[]>([]);
  languagePass = signal(false);
  msg = signal('');
  loading = signal(true);
  tracked = signal(false);
  applicationId = signal<string | null>(null);
  applicationStatus = signal<string | null>(null);
  applying = signal(false);

  ngOnInit() {
    const id = this.route.snapshot.paramMap.get('id')!;
    this.http.get<any>(`${APP.apiBase}/jobs/${id}`).subscribe({
      next: d => {
        this.job.set(d.job);
        this.score.set(d.score?.score ?? null);
        this.matched.set(d.score?.matched_skills || []);
        this.missing.set(d.score?.missing_skills || []);
        this.languagesMatched.set(d.score?.languages_matched || []);
        this.languagePass.set(!!d.score?.language_pass);
        this.loading.set(false);
        this.loadApplicationForJob(id);
      },
      error: () => this.loading.set(false),
    });
  }

  loadApplicationForJob(jobId: string) {
    this.http.get<any[]>(`${APP.apiBase}/applications/kanban`).subscribe({
      next: k => {
        for (const col of k || []) {
          for (const a of col.applications || []) {
            if (a.job?.id === jobId) {
              this.applicationId.set(a.id);
              this.applicationStatus.set(a.status);
              this.tracked.set(true);
              return;
            }
          }
        }
      },
    });
  }

  canMarkApplied(): boolean {
    const st = this.applicationStatus();
    if (!st) return true;
    return ['discovered', 'archived'].includes(st);
  }

  back() { this.location.back(); }

  track() {
    if (this.tracked()) return;
    this.http.post<{ id: string; status?: string }>(`${APP.apiBase}/applications`, { job_id: this.job().id }).subscribe({
      next: app => {
        this.tracked.set(true);
        this.applicationId.set(app.id);
        this.applicationStatus.set(app.status || 'discovered');
        this.msg.set('Added to board ✓');
        this.toast.success('Tracked → Discovered ✓');
      },
      error: err => { this.msg.set(err.error?.detail || 'Could not track (maybe already added).'); this.toast.error('Could not track.'); },
    });
  }

  markApplied() {
    if (this.applicationStatus() === 'applied' || this.applying()) return;
    this.applying.set(true);
    const patchApplied = (appId: string) => {
      this.http.patch(`${APP.apiBase}/applications/${appId}`, { status: 'applied' }).subscribe({
        next: () => {
          this.applicationId.set(appId);
          this.applicationStatus.set('applied');
          this.tracked.set(true);
          this.applying.set(false);
          this.toast.success('Marked applied ✓');
        },
        error: () => { this.applying.set(false); this.toast.error('Could not update status.'); },
      });
    };
    const appId = this.applicationId();
    if (appId) {
      patchApplied(appId);
      return;
    }
    this.http.post<{ id: string; status?: string }>(`${APP.apiBase}/applications`, { job_id: this.job().id }).subscribe({
      next: app => patchApplied(app.id),
      error: err => {
        if (err.status === 400) {
          this.http.get<any[]>(`${APP.apiBase}/applications/kanban`).subscribe({
            next: k => {
              const jobId = this.job().id;
              for (const col of k || []) {
                for (const a of col.applications || []) {
                  if (a.job?.id === jobId) {
                    patchApplied(a.id);
                    return;
                  }
                }
              }
              this.applying.set(false);
              this.toast.error('Job is on the board but could not be found.');
            },
            error: () => { this.applying.set(false); this.toast.error('Could not track job.'); },
          });
        } else {
          this.applying.set(false);
          this.toast.error('Could not track job.');
        }
      },
    });
  }

  dismiss() {
    this.http.post(`${APP.apiBase}/jobs/${this.job().id}/dismiss`, {}).subscribe({
      next: () => { this.toast.success('Dismissed ✓'); this.router.navigate(['/dashboard']); },
      error: err => {
        const detail = err.error?.detail || 'Could not dismiss.';
        this.msg.set(detail);
        this.toast.error(err.status === 409 ? 'Dismiss conflict — refresh and retry.' : detail);
      },
    });
  }
}
