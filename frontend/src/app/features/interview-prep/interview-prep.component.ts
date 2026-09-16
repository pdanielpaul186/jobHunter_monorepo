import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-prep',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
  <div class="jh-page max-w-3xl">
    <a routerLink="/dashboard" class="text-sm underline" style="color:var(--jh-muted)">← Dashboard</a>
    <h1 class="text-2xl font-extrabold tracking-tight mt-2" style="color:var(--jh-ink)">Interview prep</h1>
    @if (jobTitle()) { <p class="text-sm" style="color:var(--jh-muted)">{{ jobTitle() }} @if(company()){· {{ company() }}}</p> }

    @if (loading()) {
      <div class="jh-card mt-4"><div class="jh-skeleton h-5 w-1/2"></div><div class="jh-skeleton h-20 mt-3"></div></div>
      <div class="jh-card mt-3"><div class="jh-skeleton h-5 w-1/3"></div><div class="jh-skeleton h-24 mt-3"></div></div>
    } @else if (error()) {
      <div class="jh-card mt-4 border" style="border-color:var(--jh-red); background:var(--jh-red-soft)"><p class="text-sm" style="color:var(--jh-red)">{{ error() }}</p><button class="mt-3" (click)="load(false)">Retry</button></div>
    } @else if (prep()) {
      <div class="jh-card mt-4">
        <div class="flex flex-wrap gap-2 justify-between items-start">
          <h3 class="font-bold">Gap analysis</h3>
          <button class="jh-btn-ghost !text-xs" (click)="regenerate()" [disabled]="regenBusy()">{{ regenBusy() ? 'Refreshing…' : 'Regenerate' }}</button>
        </div>
        <div class="grid md:grid-cols-2 gap-3 mt-3">
          <div>
            <h4 class="text-xs font-bold tracking-wide uppercase" style="color:var(--jh-green)">Matched ({{ matched().length }})</h4>
            <div class="flex gap-1.5 flex-wrap mt-2">@for (s of matched(); track s) { <span class="jh-tag jh-tag-green">{{ s }}</span> } @empty { <span class="text-sm" style="color:var(--jh-muted)">None</span> }</div>
          </div>
          <div>
            <h4 class="text-xs font-bold tracking-wide uppercase" style="color:var(--jh-amber)">Gaps ({{ gaps().length }})</h4>
            <div class="flex gap-1.5 flex-wrap mt-2">@for (s of gaps(); track s) { <span class="jh-tag jh-tag-amber">{{ s }}</span> } @empty { <span class="text-sm" style="color:var(--jh-muted)">No gaps — you're ready.</span> }</div>
          </div>
        </div>
      </div>

      <div class="jh-card mt-4">
        <h3 class="font-bold">Learning resources</h3>
        <p class="text-xs mt-1" style="color:var(--jh-muted)">Curated per gap — check off as you study (saved locally).</p>
        @if (!resources().length) { <p class="text-sm mt-3" style="color:var(--jh-muted)">No resources yet — regenerate to fetch.</p> }
        <div class="grid gap-3 mt-3">
          @for (r of resources(); track r.url) {
            <label class="border rounded-xl p-3 flex gap-3 cursor-pointer hover:opacity-90" style="border-color:var(--jh-line)">
              <input type="checkbox" [checked]="done()[r.url]" (change)="toggleDone(r.url)" class="!w-auto mt-1" />
              <div class="min-w-0 flex-1">
                <a [href]="r.url" target="_blank" class="font-semibold text-sm hover:underline line-clamp-1" style="color:var(--jh-blue)">{{ r.title }}</a>
                <p class="text-xs mt-0.5" style="color:var(--jh-muted)">{{ r.skill }} · {{ r.resource_type }} · {{ r.difficulty }} · {{ r.estimated_hours }}h @if(r.provider){· {{r.provider}}}</p>
              </div>
              <span class="text-xs px-2 py-1 rounded-full font-semibold self-start shrink-0" [style.background]="r.difficulty==='beginner' ? 'var(--jh-green-soft)' : r.difficulty==='advanced' ? 'var(--jh-red-soft)' : 'var(--jh-amber-soft)'" [style.color]="r.difficulty==='beginner' ? 'var(--jh-green)' : r.difficulty==='advanced' ? 'var(--jh-red)' : 'var(--jh-amber)'">{{ r.difficulty }}</span>
            </label>
          }
        </div>
      </div>

      <div class="jh-card mt-4">
        <h3 class="font-bold">Weekly study plan</h3>
        @if (!plan().length) { <p class="text-sm mt-2" style="color:var(--jh-muted)">No plan yet.</p> }
        @for (w of plan(); track w.week) {
          <div class="border rounded-xl p-3 mt-3" style="border-color:var(--jh-line)">
            <div class="flex justify-between items-center">
              <h4 class="font-semibold text-sm">Week {{ w.week }}</h4>
              <span class="text-xs" style="color:var(--jh-muted)">{{ w.estimated_hours }}h · {{ (w.focus_skills||[]).join(', ') }}</span>
            </div>
            @if (w.milestones?.length) { <ul class="list-disc pl-5 mt-2 text-sm space-y-1" style="color:var(--jh-gray)">@for (m of w.milestones; track m) { <li>{{ m }}</li> }</ul> }
            @if (w.resources?.length) {
              <div class="flex gap-1.5 flex-wrap mt-2">@for (r of w.resources; track r.url) { <a [href]="r.url" target="_blank" class="jh-tag jh-tag-mini hover:underline">{{ r.title }}</a> }</div>
            }
          </div>
        }
      </div>
    }
  </div>
  `,
})
export class InterviewPrepComponent implements OnInit {
  private route = inject(ActivatedRoute);
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  jobId = signal('');
  jobTitle = signal(''); company = signal('');
  prep = signal<any>(null);
  matched = signal<string[]>([]);
  gaps = signal<string[]>([]);
  resources = signal<any[]>([]);
  plan = signal<any[]>([]);
  loading = signal(true);
  regenBusy = signal(false);
  error = signal('');
  done = signal<Record<string, boolean>>({});

  ngOnInit() {
    this.jobId.set(this.route.snapshot.paramMap.get('jobId') || '');
    const saved = localStorage.getItem(`jh-prep-done-${this.jobId()}`);
    if (saved) try { this.done.set(JSON.parse(saved)); } catch {}
    this.load(false);
    this.http.get<any>(`${APP.apiBase}/jobs/${this.jobId()}`).subscribe({ next: d => { this.jobTitle.set(d.job?.title||''); this.company.set(d.job?.company||''); } });
  }

  load(regen: boolean) {
    this.loading.set(true); this.error.set('');
    const url = `${APP.apiBase}/interview-prep/${this.jobId()}${regen ? '?regenerate=true' : ''}`;
    const req = regen ? this.http.post<any>(`${APP.apiBase}/interview-prep/${this.jobId()}/regenerate`, {}) : this.http.get<any>(url);
    req.subscribe({
      next: p => { this.apply(p); this.loading.set(false); },
      error: err => { this.error.set(err.error?.detail || 'Could not load prep.'); this.loading.set(false); },
    });
  }

  apply(p: any) {
    this.prep.set(p);
    this.matched.set(p.matched_skills||[]);
    this.gaps.set(p.gap_skills||[]);
    this.resources.set(p.learning_resources||[]);
    this.plan.set(p.study_plan||[]);
  }

  regenerate() {
    this.regenBusy.set(true);
    this.http.post<any>(`${APP.apiBase}/interview-prep/${this.jobId()}/regenerate`, {}).subscribe({
      next: p => { this.apply(p); this.regenBusy.set(false); this.toast.success('Prep refreshed ✓'); },
      error: err => { this.regenBusy.set(false); this.toast.error(err.error?.detail || 'Regenerate failed.'); },
    });
  }

  toggleDone(url: string) {
    const next = { ...this.done(), [url]: !this.done()[url] };
    if (!next[url]) delete next[url];
    this.done.set(next);
    localStorage.setItem(`jh-prep-done-${this.jobId()}`, JSON.stringify(next));
  }
}
