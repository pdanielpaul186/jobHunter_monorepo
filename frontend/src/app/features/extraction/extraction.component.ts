import { Component, signal, OnInit, OnDestroy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

interface ProgressEvent { pct: number; stage: string; status: string; error?: string | null; elapsed?: number; fallback?: boolean; }

@Component({
  selector: 'app-extraction',
  standalone: true,
  imports: [CommonModule, RouterLink],
  template: `
  <div class="jh-page max-w-2xl">
    <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Extracting resume</h1>
    <p class="text-sm" style="color:var(--jh-muted)">Live progress — stay here or check back via Processes. You can cancel and retry anytime.</p>

    <div class="jh-card mt-4">
      <div class="flex justify-between items-center">
        <span class="font-semibold" style="color:var(--jh-ink)">{{ stage() }}</span>
        <span class="text-2xl font-extrabold" style="color:var(--jh-blue)">{{ pct() }}%</span>
      </div>
      <div class="jh-progress mt-2"><div class="jh-progress-bar" [style.width.%]="pct()"></div></div>
      <div class="mt-3 text-sm space-y-1" style="color:var(--jh-muted)">
        <div>Elapsed: {{ elapsedText() }}</div>
        @if (usedFallback()) { <div class="px-2 py-1 rounded-lg text-xs font-medium" style="background:var(--jh-amber-soft); color:var(--jh-amber)">Model timed out — fast keyword fallback used. Review tags carefully.</div> }
        @for (line of log(); track $index) { <div>• {{ line }}</div> }
      </div>
      @if (status()==='working') {
        <div class="flex gap-2 mt-4">
          <button class="jh-btn-ghost" (click)="cancel()">Cancel</button>
          <button class="jh-btn-ghost" (click)="retry()" [disabled]="retryBusy()">Retry</button>
        </div>
      }
    </div>

    @if (status()==='done') {
      <div class="jh-card mt-4" style="border:1px solid #86efac">
        <h3 class="font-bold flex items-center gap-2" style="color:var(--jh-green)">✓ Upload successful — {{ skillCount() }} skills extracted</h3>
        <p class="text-sm mt-1" style="color:var(--jh-muted)">{{ successMsg() }}</p>
        <div class="flex gap-1.5 flex-wrap mt-3">@for (s of newSkills(); track s) { <span class="jh-tag">{{ s }}</span> }</div>
        <div class="flex gap-2 mt-4">
          <a routerLink="/resume"><button>Review my skills</button></a>
          <a routerLink="/dashboard"><button class="jh-btn-ghost">Go to jobs</button></a>
        </div>
      </div>
    }

    @if (status()==='failed') {
      <div class="jh-card mt-4" style="border:1px solid #fca5a5">
        <h3 class="font-bold" style="color:var(--jh-red)">✕ Extraction failed</h3>
        <p class="text-sm mt-1" style="color:var(--jh-gray)">{{ error() }}</p>
        <div class="flex gap-2 mt-4">
          <a routerLink="/resume"><button>Back to resume</button></a>
          <button class="jh-btn-ghost" (click)="retry()">Retry</button>
        </div>
      </div>
    }
  </div>
  `,
})
export class ExtractionComponent implements OnInit, OnDestroy {
  private route=inject(ActivatedRoute); private http=inject(HttpClient); private toast=inject(ToastService);
  private es: EventSource | null=null;
  pct=signal(0); stage=signal('Connecting…'); status=signal('working');
  log=signal<string[]>([]); error=signal(''); successMsg=signal(''); newSkills=signal<string[]>([]); skillCount=signal(0);
  elapsed=signal(0); usedFallback=signal(false); retryBusy=signal(false);
  private taskId=''; private retries=0;

  elapsedText() { const s=this.elapsed(); return `${Math.floor(s/60)}m ${s%60}s`; }

  ngOnInit() {
    this.taskId=this.route.snapshot.paramMap.get('taskId')!;
    this.connect();
  }

  connect() {
    this.es?.close();
    const token=localStorage.getItem('access_token')||'';
    this.es=new EventSource(`${APP.apiBase}/resume/upload-progress/${this.taskId}?token=${encodeURIComponent(token)}`);
    this.es.onmessage=ev=>{
      const d=JSON.parse(ev.data) as ProgressEvent;
      this.pct.set(d.pct); this.stage.set(d.stage||d.status);
      if(d.elapsed!==undefined) this.elapsed.set(d.elapsed);
      if(d.fallback) this.usedFallback.set(true);
      if(d.stage && !this.log().includes(d.stage)) this.log.update(l=>[...l, d.stage]);
      if(d.status==='done' || d.status==='failed') {
        this.status.set(d.status); this.es?.close();
        if(d.status==='done') this.fetchResult();
        else this.error.set(d.error||'Unknown error');
      }
    };
    this.es.onerror=()=>{
      if(this.retries < 3 && this.status()==='working') {
        this.retries++; this.stage.set(`Reconnecting… (${this.retries}/3)`); 
        setTimeout(()=>this.connect(), 1500);
      } else {
        this.status.set('failed'); this.error.set('Lost connection to progress stream. Check Processes or retry.'); this.es?.close();
      }
    };
  }

  fetchResult() {
    this.http.get<any>(`${APP.apiBase}/resume/upload-status/${this.taskId}`).subscribe({ next: t=>{
      const r=t.result||{}; const skills:string[]=r.extracted_skills||[];
      this.newSkills.set(skills); this.skillCount.set(skills.length);
      this.successMsg.set(
        r.current_title
          ? `Role detected: ${r.current_title}. Skills merged — we set primary search skills when your resume has enough tech signal (edit on Resume).`
          : 'Skills merged — we set primary search skills when your resume has enough tech signal. Set your title on the Resume page if needed.',
      );
      this.toast.success('Resume processed ✓');
    }});
  }

  cancel() { this.es?.close(); this.status.set('failed'); this.error.set('Cancelled by you — upload again from Resume.'); }
  retry() { this.retryBusy.set(true); this.status.set('working'); this.error.set(''); this.pct.set(0); this.stage.set('Retrying…'); this.retries=0; this.connect(); setTimeout(()=>this.retryBusy.set(false), 800); }

  ngOnDestroy() { this.es?.close(); }
}
