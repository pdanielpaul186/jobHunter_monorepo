import { Component, signal, OnInit, OnDestroy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';

interface ProgressEvent { pct: number; stage: string; status: string; error?: string | null; elapsed?: number; fallback?: boolean; }

@Component({
  selector: 'app-extraction',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
  <div class="jh-page max-w-2xl">
    <h1 class="text-2xl font-bold mb-4">Extracting resume</h1>

    <div class="jh-card mb-4">
      <div class="flex justify-between items-center mb-2">
        <strong>{{ stage() }}</strong>
        <span class="text-2xl font-bold">{{ pct() }}%</span>
      </div>
      <div class="jh-progress"><div class="jh-progress-bar" [style.width.%]="pct()"></div></div>
      <div class="mt-2 text-sm text-gray-500">
        <div>Elapsed: {{ elapsedText() }} (local CPU — usually 2–6 min)</div>
        @if (usedFallback()) { <div>Model timed out — fast keyword fallback used. Review tags carefully.</div> }
        @for (line of log(); track $index) { <div>• {{ line }}</div> }
      </div>
    </div>

    @if (status() === 'done') {
      <div class="jh-card mb-4" style="border-color:var(--jh-green)">
        <h3 class="font-semibold text-green-600">✓ Upload successful — {{ skillCount() }} skills extracted</h3>
        <p class="text-sm text-gray-500">{{ successMsg() }}</p>
        <div class="flex gap-2 mt-2" style="flex-wrap:wrap">
          @for (s of newSkills(); track s) { <span class="jh-tag">{{ s }}</span> }
        </div>
        <div class="flex gap-2 mt-2">
          <a routerLink="/resume"><button>Review my skills</button></a>
          <a routerLink="/dashboard"><button>Go to jobs</button></a>
        </div>
      </div>
    }

    @if (status() === 'failed') {
      <div class="jh-card mb-4" style="border-color:var(--jh-red)">
        <h3 class="font-semibold text-red-600">✕ Extraction failed</h3>
        <p class="text-sm">{{ error() }}</p>
        <div class="mt-2"><a routerLink="/resume"><button>Back to resume</button></a></div>
      </div>
    }
  </div>
  `,
})
export class ExtractionComponent implements OnInit, OnDestroy {
  private route = inject(ActivatedRoute);
  private http = inject(HttpClient);
  private es: EventSource | null = null;

  pct = signal(0); stage = signal('Connecting…'); status = signal('working');
  log = signal<string[]>([]);
  error = signal(''); successMsg = signal(''); newSkills = signal<string[]>([]); skillCount = signal(0);
  elapsed = signal(0); usedFallback = signal(false);

  elapsedText() {
    const s = this.elapsed();
    return `${Math.floor(s / 60)}m ${s % 60}s`;
  }

  ngOnInit() {
    const id = this.route.snapshot.paramMap.get('taskId')!;
    const token = localStorage.getItem('access_token') || '';
    this.es = new EventSource(`${APP.apiBase}/resume/upload-progress/${id}?token=${encodeURIComponent(token)}`);
    this.es.onmessage = ev => {
      const d = JSON.parse(ev.data) as ProgressEvent;
      this.pct.set(d.pct);
      this.stage.set(d.stage || d.status);
      if (d.elapsed !== undefined) this.elapsed.set(d.elapsed);
      if (d.fallback) this.usedFallback.set(true);
      if (d.stage && !this.log().includes(d.stage)) this.log.update(l => [...l, d.stage]);
      if (d.status === 'done' || d.status === 'failed') {
        this.status.set(d.status);
        this.es?.close();
        if (d.status === 'done') this.fetchResult(id);
        else this.error.set(d.error || 'Unknown error');
      }
    };
    this.es.onerror = () => {
      this.status.set('failed');
      this.error.set('Lost connection to progress stream. Check Processes or retry.');
      this.es?.close();
    };
  }

  fetchResult(id: string) {
    this.http.get<any>(`${APP.apiBase}/resume/upload-status/${id}`).subscribe({ next: t => {
      const r = t.result || {};
      const skills: string[] = r.extracted_skills || [];
      this.newSkills.set(skills);
      this.skillCount.set(skills.length);
      this.successMsg.set(r.current_title ? `Role detected: ${r.current_title}. Skills merged into your profile.` : 'Skills merged into your profile. Set your title on the resume page if needed.');
    }});
  }

  ngOnDestroy() { this.es?.close(); }
}
