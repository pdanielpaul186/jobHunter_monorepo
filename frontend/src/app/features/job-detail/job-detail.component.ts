import { Component, signal, OnInit, inject, computed } from '@angular/core';
import { CommonModule, Location } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-job-detail',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
  <div class="jh-page max-w-3xl">
    <button class="jh-btn-ghost !px-3 !py-1.5 text-sm mb-4" (click)="back()">← Back</button>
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
          <a [href]="job().job_url" target="_blank" class="inline-flex mt-3 text-sm font-medium underline" style="color:var(--jh-blue)">Open original posting →</a>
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
          <div class="flex gap-1.5 mt-3 flex-wrap">
            @for (s of job().skills_required; track s) { <span class="jh-tag jh-tag-mini">{{ s }}</span> }
          </div>
        }
      </div>

      <div class="flex flex-wrap gap-2">
        <button (click)="track()" [disabled]="tracked()"> {{ tracked() ? 'Tracked ✓' : 'Track this job' }}</button>
        <a [routerLink]="['/prep', job().id]"><button class="jh-btn-ghost">Interview prep</button></a>
        <button class="jh-btn-danger" (click)="dismiss()">Dismiss ✕</button>
        @if (job().job_url) { <a [href]="job().job_url" target="_blank"><button class="jh-btn-ghost">Open posting →</button></a> }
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
      },
      error: () => this.loading.set(false),
    });
  }

  back() { this.location.back(); }

  track() {
    if (this.tracked()) return;
    this.http.post(`${APP.apiBase}/applications`, { job_id: this.job().id }).subscribe({
      next: () => { this.tracked.set(true); this.msg.set('Added to board ✓'); this.toast.success('Tracked → Discovered ✓'); },
      error: err => { this.msg.set(err.error?.detail || 'Could not track (maybe already added).'); this.toast.error('Could not track.'); },
    });
  }

  dismiss() {
    this.http.post(`${APP.apiBase}/jobs/${this.job().id}/dismiss`, {}).subscribe({
      next: () => { this.toast.success('Dismissed ✓'); this.router.navigate(['/dashboard']); },
      error: err => { this.msg.set(err.error?.detail || 'Could not dismiss.'); this.toast.error('Could not dismiss.'); },
    });
  }
}
