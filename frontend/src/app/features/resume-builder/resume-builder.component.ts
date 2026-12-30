import { Component, signal, OnInit, OnDestroy, inject } from '@angular/core';
import { DomSanitizer, SafeResourceUrl } from '@angular/platform-browser';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { Router } from '@angular/router';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-resume',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
  <div class="jh-page max-w-3xl">
    <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Resume & Skills</h1>
    <p class="text-sm mt-1 mb-4" style="color:var(--jh-muted)">Upload → tune skills → re-match. Three steps, no duplicate saves.</p>

    <div class="flex gap-2 mb-4">
      @for (s of steps; track s.id) {
        <button class="flex-1 py-2.5 rounded-xl border text-sm font-semibold transition-colors"
          [style.background]="step()===s.id ? 'var(--jh-blue)' : 'var(--jh-card)'"
          [style.color]="step()===s.id ? '#fff' : 'var(--jh-gray)'"
          [style.borderColor]="step()===s.id ? 'var(--jh-blue)' : 'var(--jh-line)'"
          (click)="goStep(s.id)">{{ s.label }}</button>
      }
    </div>

    @if (step()===1) {
      <div class="jh-card">
        <h3 class="font-bold">1 · Upload resume</h3>
        <p class="text-sm mt-1" style="color:var(--jh-muted)">PDF or DOCX. Extraction runs in background — you'll see live progress.</p>
        <div class="mt-4 border-2 border-dashed rounded-xl p-6 text-center" style="border-color:var(--jh-line); background:color-mix(in srgb, var(--jh-bg) 60%, var(--jh-card))">
          <input type="file" accept=".pdf,.docx,.doc" (change)="onFile($event)" class="block w-full max-w-xs mx-auto" />
          <p class="text-xs mt-2" style="color:var(--jh-muted)">Drop or choose file · max ~5 MB</p>
        </div>
        @if (uploadError()) { <p class="text-sm mt-3 px-3 py-2 rounded-lg" style="background:var(--jh-red-soft); color:var(--jh-red)">{{ uploadError() }}</p> }
        @if (versions().length) {
          <div class="mt-4">
            <h4 class="font-semibold text-sm">Recent versions</h4>
            <div class="grid gap-2 mt-2">
              @for (v of versions().slice(0,3); track v.id) {
                <div class="flex justify-between items-center border rounded-lg px-3 py-2 text-sm" style="border-color:var(--jh-line)">
                  <span>{{ v.template_name }} · {{ v.created_at | date:'short' }}</span>
                  <span class="flex gap-2">
                    @if (v.pdf_url) { <a [href]="v.pdf_url" target="_blank" class="underline" style="color:var(--jh-blue)">PDF</a> }
                    @if (v.docx_url) { <a [href]="v.docx_url" target="_blank" class="underline" style="color:var(--jh-blue)">DOCX</a> }
                  </span>
                </div>
              }
            </div>
          </div>
        }
        @if (hasResumeText()) { <ng-container *ngTemplateOutlet="previewBlock" /> }
      </div>
    }

    @if (step()===2) {
      @if (loading()) {
        <div class="jh-card"><div class="jh-skeleton h-5 w-1/3"></div><div class="jh-skeleton h-10 mt-3"></div><div class="jh-skeleton h-24 mt-3"></div></div>
      } @else {
        <div class="jh-card mb-4">
          <h3 class="font-bold">Current title</h3>
          <p class="text-xs mt-1" style="color:var(--jh-muted)">Auto-filled from latest upload — correct if wrong. Saved together with skills below.</p>
          <input class="jh-input mt-3" [(ngModel)]="currentTitle" placeholder="e.g. Senior Data Analyst" />
          @if (titleSaved()) { <p class="text-xs mt-2 font-medium" style="color:var(--jh-green)">Title queued — save skills to persist ✓</p> }
        </div>

        <div class="jh-card">
          <div class="flex justify-between items-start gap-3">
            <div>
              <h3 class="font-bold">My skills ({{ skills().length }})</h3>
              <p class="text-xs mt-1" style="color:var(--jh-muted)"><strong>Primary</strong> skills drive job searches — we star at least 3 from each upload; remove or change any time, then save.</p>
            </div>
            <button (click)="saveAll()" [disabled]="saving()" class="shrink-0">{{ saving() ? 'Saving…' : 'Save all' }}</button>
          </div>
          @if (skillsSaved()) { <p class="text-sm mt-2 font-medium" style="color:var(--jh-green)">Saved ✓ — re-matching now improves scores.</p> }
          <div class="flex gap-1.5 flex-wrap mt-3">
            @for (s of skills(); track s) {
              <span class="jh-tag" [class.jh-tag-primary]="isPrimary(s)">{{ s }}
                <button class="jh-tag-star" (click)="togglePrimary(s)" [title]="isPrimary(s) ? 'Unmark primary' : 'Mark primary'">{{ isPrimary(s) ? '★' : '☆' }}</button>
                <button class="jh-tag-x" (click)="removeSkill(s)">✕</button>
              </span>
            }
            @empty { <span class="text-sm" style="color:var(--jh-muted)">No skills yet — upload or add below.</span> }
          </div>
          @if (primary().length) { <p class="text-xs mt-2" style="color:var(--jh-muted)">Primary: {{ primary().join(', ') }}</p> }

          <h4 class="font-semibold text-sm mt-4">Skill confidence</h4>
          <p class="text-xs" style="color:var(--jh-muted)">How often each skill appeared in jobs you applied/interviewed/won.</p>
          <div class="mt-2 space-y-2">
            @for (c of confidence(); track c.skill) {
              <div>
                <div class="flex justify-between text-xs"><span class="font-medium" style="color:var(--jh-ink)">{{ c.skill }}</span><span style="color:var(--jh-muted)">{{ c.confidence }}% · {{ c.applied }} applied</span></div>
                <div class="jh-progress !h-2 mt-1"><div class="jh-progress-bar" [style.width.%]="c.confidence" [style.background]="c.confidence >= 60 ? 'var(--jh-green)' : c.confidence >= 30 ? 'var(--jh-amber)' : 'var(--jh-blue)'"></div></div>
              </div>
            } @empty { <p class="text-xs" style="color:var(--jh-muted)">No history yet — bars fill as you apply.</p> }
          </div>

          <div class="flex gap-2 mt-4">
            <input class="jh-input flex-1" [(ngModel)]="newName" placeholder="Add a skill, Enter to add" (keyup.enter)="addSkill()" />
            <button class="jh-btn-ghost" (click)="addSkill()">Add</button>
          </div>
          <div class="flex gap-2 mt-3">
            <button class="jh-btn-ghost !text-sm" (click)="rescore()">Re-match jobs</button>
            @if (rescoreMsg()) { <span class="text-xs self-center" style="color:var(--jh-muted)">{{ rescoreMsg() }}</span> }
          </div>
        </div>
      }
    }

    @if (step()===3) {
      <div class="jh-card text-center py-6">
        <h3 class="font-bold">3 · Preview & re-match</h3>
        <p class="text-sm mt-1" style="color:var(--jh-muted)">PDF preview reflects your upload plus saved skills. Re-match to refresh job scores.</p>
        @if (hasResumeText()) { <ng-container *ngTemplateOutlet="previewBlock" /> }
        @else { <p class="text-sm mt-4" style="color:var(--jh-amber)">Upload a resume in step 1 to see a preview here.</p> }
        <div class="flex justify-center gap-2 mt-4">
          <button (click)="rescore()">Re-match now</button>
          <button class="jh-btn-ghost" (click)="goStep(2)">Back to skills</button>
        </div>
        @if (rescoreMsg()) { <p class="text-sm mt-3" style="color:var(--jh-muted)">{{ rescoreMsg() }}</p> }
        <p class="text-xs mt-4" style="color:var(--jh-muted)">Job-specific tailored PDFs: open a job and generate (Phase 4).</p>
      </div>
    }

    <ng-template #previewBlock>
      <div class="mt-4 text-left">
        <div class="flex flex-wrap justify-between items-center gap-2 mb-2">
          <h4 class="font-semibold text-sm" style="color:var(--jh-ink)">Master resume (PDF)</h4>
          <button type="button" class="jh-btn-ghost !text-xs !py-1" (click)="loadPreview(true)" [disabled]="previewLoading()">{{ previewLoading() ? 'Generating…' : 'Refresh PDF' }}</button>
        </div>
        <p class="text-xs mb-3" style="color:var(--jh-muted)">ATS layout (Arial, single column, selectable text). Built from stored text + skills — not your original file.</p>
        @if (atsReport(); as ats) {
          <div class="flex flex-wrap items-center gap-2 mb-3 p-3 rounded-xl border text-sm" style="border-color:var(--jh-line); background:var(--jh-bg)">
            <span class="font-bold" style="color:var(--jh-ink)">ATS score: {{ ats.score }}/100</span>
            <span class="px-2 py-0.5 rounded-full text-xs font-semibold"
              [style.background]="ats.score >= 75 ? 'var(--jh-green-soft)' : ats.score >= 55 ? 'var(--jh-amber-soft)' : 'var(--jh-red-soft)'"
              [style.color]="ats.score >= 75 ? 'var(--jh-green)' : ats.score >= 55 ? 'var(--jh-amber)' : 'var(--jh-red)'">{{ ats.grade }}</span>
            <span class="text-xs" style="color:var(--jh-muted)">{{ ats.char_count }} chars extracted from PDF</span>
            @if (!ats.extractable) { <span class="text-xs font-medium" style="color:var(--jh-red)">Text extraction weak</span> }
          </div>
          @if (ats.issues?.length) {
            <ul class="text-xs mb-2 list-disc pl-5" style="color:var(--jh-amber)">
              @for (i of ats.issues; track i) { <li>{{ i }}</li> }
            </ul>
          }
          @if (ats.tips?.length) {
            <ul class="text-xs mb-3 list-disc pl-5" style="color:var(--jh-muted)">
              @for (t of ats.tips; track t) { <li>{{ t }}</li> }
            </ul>
          }
        }
        @if (previewError()) {
          <p class="text-sm px-3 py-2 rounded-lg" style="background:var(--jh-red-soft); color:var(--jh-red)">{{ previewError() }}</p>
        } @else if (previewLoading()) {
          <div class="jh-skeleton w-full rounded-lg" style="height:min(70vh, 720px)"></div>
        } @else if (previewUrl()) {
          <iframe [src]="previewUrl()!" class="w-full rounded-lg border" style="height:min(70vh, 720px); border-color:var(--jh-line)" title="Resume preview"></iframe>
        }
      </div>
    </ng-template>
  </div>
  `,
})
export class ResumeBuilderComponent implements OnInit, OnDestroy {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  private router = inject(Router);
  private sanitizer = inject(DomSanitizer);
  steps = [{ id:1, label:'1 · Upload' }, { id:2, label:'2 · Skills' }, { id:3, label:'3 · Preview' }];
  step = signal(1);
  skills = signal<string[]>([]);
  primary = signal<string[]>([]);
  currentTitle = '';
  newName = '';
  saving = signal(false); skillsSaved = signal(false); titleSaved = signal(false);
  uploadError = signal(''); rescoreMsg = signal('');
  confidence = signal<any[]>([]);
  versions = signal<any[]>([]);
  loading = signal(true);
  hasResumeText = signal(false);
  previewLoading = signal(false);
  previewError = signal('');
  previewUrl = signal<SafeResourceUrl | null>(null);
  atsReport = signal<{
    score: number;
    grade: string;
    char_count: number;
    extractable: boolean;
    issues?: string[];
    tips?: string[];
  } | null>(null);
  private previewObjectUrl: string | null = null;

  ngOnInit() { this.loadProfile(); this.loadVersions(); }

  ngOnDestroy() { this.revokePreview(); }

  goStep(id: number) {
    this.step.set(id);
    if (id === 3 && this.hasResumeText()) this.loadPreview();
    if (id === 1 && this.hasResumeText() && !this.previewUrl()) this.loadPreview();
  }

  private revokePreview() {
    if (this.previewObjectUrl) {
      URL.revokeObjectURL(this.previewObjectUrl);
      this.previewObjectUrl = null;
    }
    this.previewUrl.set(null);
    this.atsReport.set(null);
  }

  loadAtsReport() {
    this.http.get<any>(`${APP.apiBase}/resume/preview/ats-report`).subscribe({
      next: r => this.atsReport.set(r),
      error: () => this.atsReport.set(null),
    });
  }

  loadPreview(refresh = false) {
    if (!this.hasResumeText()) return;
    this.previewLoading.set(true);
    this.previewError.set('');
    this.revokePreview();
    this.atsReport.set(null);
    const params: Record<string, string> = {};
    if (refresh) params['refresh'] = 'true';
    this.http.get(`${APP.apiBase}/resume/preview`, { responseType: 'blob', params }).subscribe({
      next: blob => {
        this.previewLoading.set(false);
        const type = blob.type || '';
        if (!type.includes('pdf') && blob.size < 4096) {
          this.previewError.set('Could not load PDF preview.');
          return;
        }
        this.previewObjectUrl = URL.createObjectURL(blob);
        this.previewUrl.set(this.sanitizer.bypassSecurityTrustResourceUrl(this.previewObjectUrl));
        this.loadAtsReport();
      },
      error: err => {
        void this.setPreviewError(err);
      },
    });
  }

  private async setPreviewError(err: unknown) {
    this.previewLoading.set(false);
    let msg = 'Could not generate PDF preview.';
    const body = (err as { error?: unknown })?.error;
    if (body instanceof Blob) {
      try {
        const parsed = JSON.parse(await body.text()) as { detail?: string };
        if (parsed.detail) msg = parsed.detail;
      } catch { /* keep default */ }
    } else if (body && typeof body === 'object' && 'detail' in body) {
      const detail = (body as { detail?: string }).detail;
      if (detail) msg = detail;
    }
    this.previewError.set(msg);
  }

  loadVersions() { this.http.get<any[]>(`${APP.apiBase}/resume/versions`).subscribe({ next: v=>this.versions.set(v||[]) }); }

  loadProfile() {
    let pending=2; const done=()=>{ if(--pending===0) this.loading.set(false); };
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({
      next: u => {
        this.currentTitle = u.preferences?.current_title || '';
        this.skills.set([...(u.skills || [])]);
        this.primary.set([...(u.preferences?.primary_skills || [])]);
        this.hasResumeText.set(!!u.has_resume_text);
        if (u.has_resume_text) this.loadPreview();
      },
      error: done,
      complete: done,
    });
    this.http.get<any[]>(`${APP.apiBase}/users/me/skill-confidence`).subscribe({ next: c=>this.confidence.set(c||[]), error: done, complete: done });
  }

  isPrimary(n:string): boolean { return this.primary().some(p=>p.toLowerCase()===n.toLowerCase()); }
  togglePrimary(n:string) {
    if (this.isPrimary(n)) this.primary.update(l=>l.filter(p=>p.toLowerCase()!==n.toLowerCase()));
    else this.primary.update(l=>[...l, n]);
    this.skillsSaved.set(false); this.titleSaved.set(false);
  }

  onFile(ev: Event) {
    const f=(ev.target as HTMLInputElement).files?.[0]; if(!f) return;
    const fd=new FormData(); fd.append('file', f); this.uploadError.set('');
    this.http.post<any>(`${APP.apiBase}/resume/upload`, fd).subscribe({
      next: res=>{ this.toast.info('Upload accepted — extracting…'); this.router.navigate(['/extraction', res.task_id]); },
      error: err=>{ this.uploadError.set(err.error?.detail||'Upload failed.'); this.toast.error('Upload failed.'); },
    });
  }

  addSkill() {
    const n=this.newName.trim().replace(/\s+/g,' '); if(!n) return;
    if (!this.skills().some(s=>s.toLowerCase()===n.toLowerCase())) this.skills.update(l=>[...l, n]);
    this.newName=''; this.skillsSaved.set(false);
  }
  removeSkill(n:string) { this.skills.update(l=>l.filter(s=>s!==n)); this.primary.update(l=>l.filter(p=>p.toLowerCase()!==n.toLowerCase())); this.skillsSaved.set(false); }

  saveAll() {
    this.saving.set(true);
    const valid=this.primary().filter(p=>this.skills().some(s=>s.toLowerCase()===p.toLowerCase()));
    this.http.put<string[]>(`${APP.apiBase}/users/me/skills`, this.skills()).subscribe({
      next: list=> {
        this.skills.set(list);
        this.http.put(`${APP.apiBase}/users/me/preferences`, { primary_skills: valid, current_title: this.currentTitle||null }).subscribe({
          next: ()=> {
            this.primary.set(valid);
            this.saving.set(false);
            this.skillsSaved.set(true);
            this.titleSaved.set(false);
            this.toast.success('Saved ✓');
            if (this.hasResumeText()) this.loadPreview(true);
          },
          error: ()=>{ this.saving.set(false); this.toast.error('Could not save.'); },
        });
      },
      error: ()=>{ this.saving.set(false); this.toast.error('Could not save skills.'); },
    });
  }

  rescore() {
    this.rescoreMsg.set('Re-matching in background…');
    this.http.post<any>(`${APP.apiBase}/jobs/rescore`, {}).subscribe({
      next: r=>{ this.rescoreMsg.set(r.detail||'Started.'); this.toast.success('Re-matching started ✓'); },
      error: ()=>{ this.rescoreMsg.set('Could not start.'); this.toast.error('Could not re-match.'); },
    });
  }
}
