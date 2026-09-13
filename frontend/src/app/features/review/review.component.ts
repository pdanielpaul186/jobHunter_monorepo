import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { HttpClient } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-review',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
  <div class="jh-page">
    <h1 class="text-2xl font-bold mb-2">Review — below threshold</h1>
    <p class="text-sm text-gray-500 mb-4">Jobs that didn't reach your threshold. Skim for false rejects — same work, different title still matches on skills. Track anything worth pursuing.</p>
    <div class="grid gap-3 md:grid-cols-3">
      @for (j of jobs(); track j.job.id) {
        <div class="jh-card">
          <div class="flex justify-between items-center">
            <a [routerLink]="['/jobs', j.job.id]" class="font-semibold">{{ j.job.title }}</a>
            <span class="flex gap-2 items-center"><span class="jh-score" [class.jh-score-high]="(j.score?.score || 0) >= 60" [class.jh-score-mid]="(j.score?.score || 0) >= 40 && (j.score?.score || 0) < 60">{{ j.score?.score }}%</span><button class="jh-tag-x" (click)="dismiss(j.job.id)" title="Dismiss — hide this job">✕</button></span>
          </div>
          <div class="text-sm text-gray-600 mt-1">
            <span class="jh-source jh-source-{{ j.job.source }}">{{ j.job.source }}</span>
            {{ j.job.company }} • {{ j.job.location }}
          </div>
          <div class="flex gap-2 mt-2" style="flex-wrap:wrap">
            @for (s of (j.score?.matched_skills || []).slice(0, 5); track s) { <span class="jh-tag jh-tag-mini jh-tag-green">{{ s }}</span> }
            @for (s of (j.score?.missing_skills || []).slice(0, 3); track s) { <span class="jh-tag jh-tag-mini jh-tag-amber">{{ s }}</span> }
            @if (!(j.score?.matched_skills || []).length && !(j.score?.missing_skills || []).length) { <span class="text-sm text-gray-500">No skill data</span> }
          </div>
          <div class="mt-2 flex gap-2">
            <button class="jh-btn-small jh-btn-go" (click)="track(j.job.id)">Track anyway → Discovered</button>
            @if (j.job.job_url) { <a [href]="j.job.job_url" target="_blank" class="text-gray-600 underline text-sm" style="align-self:center">Open posting →</a> }
            @if (tracked()[j.job.id]) { <span class="text-green-600 text-sm ml-2" style="align-self:center">Tracked ✓</span> }
          </div>
        </div>
      } @empty {
        <p class="text-gray-500">Nothing below threshold — everything made the cut, or no jobs yet.</p>
      }
    </div>
  </div>
  `,
})
export class ReviewComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  jobs = signal<any[]>([]);
  tracked = signal<Record<string, boolean>>({});

  ngOnInit() { this.load(); }
  load() {
    this.http.get<any>(`${APP.apiBase}/jobs?threshold_met=false&page_size=50`).subscribe({
      next: r => this.jobs.set((r.jobs || []).sort((a: any, b: any) => (b.score?.score || 0) - (a.score?.score || 0))),
    });
  }
  dismiss(jobId: string) {
    this.http.post(`${APP.apiBase}/jobs/${jobId}/dismiss`, {}).subscribe({
      next: () => { this.jobs.update(list => list.filter(j => j.job.id !== jobId)); this.toast.success('Job dismissed — hidden everywhere ✓'); },
      error: () => this.toast.error('Could not dismiss.'),
    });
  }

  track(jobId: string) {
    this.http.post(`${APP.apiBase}/applications`, { job_id: jobId }).subscribe({
      next: () => {
        // Drop it from the review list in place — no full reload, scroll stays put
        this.jobs.update(list => list.filter(j => j.job.id !== jobId));
        this.toast.success('Tracked → Discovered ✓');
      },
      error: () => this.toast.error('Could not track this job.'),
    });
  }
}
