import { Component, signal, OnInit, inject } from '@angular/core';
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
  <div class="jh-page max-w-2xl">
    <div class="mb-2"><button class="jh-btn-small" (click)="back()">← Back</button></div>
    @if (job()) {
      <div class="jh-card mb-4">
        <h1 class="text-2xl font-bold">{{ job().title }}</h1>
        <p class="text-gray-500"><span class="jh-source jh-source-{{ job().source }}">{{ job().source }}</span> {{ job().company }} • {{ job().location }}</p>
        @if (score() !== null) {
          @if (languagePass()) { <p class="mt-2"><span class="jh-tag jh-tag-primary">Passed on language: {{ languagesMatched().join(', ') }}</span></p> }
          <p class="mt-2"><strong>Match: {{ score() }}%</strong> of required skills you have</p>
        }
      </div>

      <div class="jh-card mb-4">
        <h3 class="font-semibold mb-2">Your matching skills ({{ matched().length }})</h3>
        <div class="flex gap-2" style="flex-wrap:wrap">
          @for (s of matched(); track s) { <span class="jh-tag">{{ s }}</span> }
          @empty { <span class="text-sm text-gray-500">None yet.</span> }
        </div>
      </div>

      <div class="jh-card mb-4">
        <h3 class="font-semibold mb-2">Missing skills ({{ missing().length }})</h3>
        <div class="flex gap-2" style="flex-wrap:wrap">
          @for (s of missing(); track s) { <span class="jh-tag" style="background:#fef3c7;color:var(--jh-amber);border-color:#fde68a">{{ s }}</span> }
          @empty { <span class="text-sm text-gray-500">None — full match.</span> }
        </div>
      </div>

      <div class="jh-card mb-4">
        <h3 class="font-semibold mb-2">Description</h3>
        <p class="text-sm" style="white-space:pre-wrap">{{ job().description || '—' }}</p>
        @if (job().requirements) {
          <h3 class="font-semibold mb-2 mt-2">Requirements</h3>
          <p class="text-sm" style="white-space:pre-wrap">{{ job().requirements }}</p>
        }
      </div>

      <div class="flex gap-2">
        <button (click)="track()">Track this job</button>
        <a [routerLink]="['/prep', job().id]"><button>Interview prep</button></a>
        <button class="jh-btn-danger" (click)="dismiss()">Dismiss job ✕</button>
      </div>
      @if (msg()) { <p class="text-sm mt-2">{{ msg() }}</p> }
    } @else {
      <p>Loading…</p>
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

  ngOnInit() {
    const id = this.route.snapshot.paramMap.get('id')!;
    this.http.get<any>(`${APP.apiBase}/jobs/${id}`).subscribe({ next: d => {
      this.job.set(d.job);
      this.score.set(d.score?.score ?? null);
      this.matched.set(d.score?.matched_skills || []);
      this.missing.set(d.score?.missing_skills || []);
      this.languagesMatched.set(d.score?.languages_matched || []);
      this.languagePass.set(!!d.score?.language_pass);
    }});
  }

  back() { this.location.back(); }

  track() {
    this.http.post(`${APP.apiBase}/applications`, { job_id: this.job().id }).subscribe({
      next: () => { this.msg.set('Added to your board ✓'); this.toast.success('Tracked → Discovered ✓'); },
      error: err => { this.msg.set(err.error?.detail || 'Could not track (maybe already added).'); this.toast.error('Could not track.'); },
    });
  }

  dismiss() {
    this.http.post(`${APP.apiBase}/jobs/${this.job().id}/dismiss`, {}).subscribe({
      next: () => { this.toast.success('Job dismissed — hidden everywhere ✓'); this.router.navigate(['/dashboard']); },
      error: err => { this.msg.set(err.error?.detail || 'Could not dismiss.'); this.toast.error('Could not dismiss.'); },
    });
  }
}
