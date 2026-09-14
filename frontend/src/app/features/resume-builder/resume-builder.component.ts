import { Component, signal, OnInit, inject } from '@angular/core';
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
  <div class="jh-page max-w-2xl">
    <h1 class="text-2xl font-bold mb-4">Resume & Skills</h1>

    <div class="jh-card mb-4">
      <h3 class="font-semibold mb-2">1. Upload resume (PDF/DOCX)</h3>
      <p class="text-xs text-gray-500 mb-2">Extraction runs in the background — you'll be taken to a live progress page.</p>
      <input type="file" accept=".pdf,.docx,.doc" (change)="onFile($event)">
      @if (uploadError()) { <p class="text-sm text-red-600 mt-2">{{ uploadError() }}</p> }
    </div>

    @if (loading()) {
      <div class="jh-card mb-4">
        <div class="jh-skeleton jh-skeleton-text" style="width:40%"></div>
        <div class="jh-skeleton jh-skeleton-text mt-2" style="width:100%;height:2.2rem"></div>
      </div>
      <div class="jh-card mb-4">
        <div class="jh-skeleton jh-skeleton-text" style="width:30%"></div>
        <div class="jh-skeleton jh-skeleton-card mt-2"></div>
        <div class="jh-skeleton jh-skeleton-card mt-2"></div>
      </div>
    } @else {
      <div class="jh-card mb-4">
        <h3 class="font-semibold mb-2">2. Current title</h3>
        <p class="text-xs text-gray-500 mb-2">Auto-filled from your latest role on upload — correct it here if wrong.</p>
        <input class="jh-input" [(ngModel)]="currentTitle" placeholder="e.g. Senior Data Analyst">
        <div class="mt-2"><button (click)="saveTitle()">Save title</button>
        @if (titleSaved()) { <span class="text-green-600 text-sm ml-2">Saved ✓</span> }</div>
      </div>

      <div class="jh-card mb-4">
        <div class="flex justify-between items-center mb-2">
          <h3 class="font-semibold">3. My skills ({{ skills().length }})</h3>
          <button (click)="saveSkills()" [disabled]="saving()">Save skills</button>
        </div>
        <p class="text-xs text-gray-500 mb-2">Jobs match on skill names present in the description — you decide what to apply for. Merged automatically on upload; add or remove freely here. Star skills as <strong>primary</strong> — searches prioritize them.</p>
        @if (skillsSaved()) { <p class="text-green-600 text-sm mb-2">Saved ✓ — scores update after re-matching.</p> }
        <div class="flex gap-2 mb-2" style="flex-wrap:wrap">
          @for (s of skills(); track s) {
            <span class="jh-tag" [class.jh-tag-primary]="isPrimary(s)">{{ s }}
              <button class="jh-tag-star" (click)="togglePrimary(s)" [title]="isPrimary(s) ? 'Unmark primary' : 'Mark primary'">{{ isPrimary(s) ? '★' : '☆' }}</button>
              <button class="jh-tag-x" (click)="removeSkill(s)">✕</button>
            </span>
          }
          @empty { <span class="text-sm text-gray-500">No skills yet — upload a resume or add below.</span> }
        </div>
        @if (primary().length) { <p class="text-xs text-gray-500 mb-2">Primary: {{ primary().join(', ') }}</p> }
        <h3 class="font-semibold mt-2 mb-1">Skill confidence — from your apply history</h3>
        <p class="text-xs text-gray-500 mb-2">How often each skill appeared in jobs you applied, interviewed, or won. High bars = proven winners worth leaning on for the next apply.</p>
        @for (c of confidence(); track c.skill) {
          <div class="mb-1">
            <div class="flex justify-between text-xs"><span>{{ c.skill }}</span><span class="text-gray-500">{{ c.confidence }}% · {{ c.applied }} applied · {{ c.interview }} interviews · {{ c.offered }} offers</span></div>
            <div class="jh-progress" style="height:0.6rem"><div class="jh-progress-bar" [style.width.%]="c.confidence"></div></div>
          </div>
      } @empty {
        <p class="text-xs text-gray-500">No history yet — bars fill in as you apply.</p>
      }
      <div class="flex gap-2 mt-2">
        <input class="jh-input" [(ngModel)]="newName" placeholder="Add a skill, Enter to add" (keyup.enter)="addSkill()" style="flex:2">
        <button (click)="addSkill()">Add</button>
      </div>
      <div class="mt-2"><button (click)="rescore()">Re-match jobs against my skills</button>
      @if (rescoreMsg()) { <span class="text-sm text-gray-500 ml-2">{{ rescoreMsg() }}</span> }</div>
      </div>
    }
  </div>
  `,
})
export class ResumeBuilderComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  private router = inject(Router);
  skills = signal<string[]>([]);
  primary = signal<string[]>([]);
  currentTitle = '';
  newName = '';
  saving = signal(false); skillsSaved = signal(false); titleSaved = signal(false);
  uploadError = signal(''); rescoreMsg = signal('');

  confidence = signal<any[]>([]);
  loading = signal(true);

  ngOnInit() { this.loadProfile(); }

  loadProfile() {
    let pending = 2;
    const done = () => { if (--pending === 0) this.loading.set(false); };
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({
      next: u => {
        this.currentTitle = u.preferences?.current_title || '';
        this.skills.set([...(u.skills || [])]);
        this.primary.set([...(u.preferences?.primary_skills || [])]);
      },
      error: () => done(),
      complete: done,
    });
    this.http.get<any[]>(`${APP.apiBase}/users/me/skill-confidence`).subscribe({
      next: c => this.confidence.set(c || []),
      error: () => done(),
      complete: done,
    });
  }

  isPrimary(name: string): boolean {
    return this.primary().some(p => p.toLowerCase() === name.toLowerCase());
  }

  togglePrimary(name: string) {
    if (this.isPrimary(name)) {
      this.primary.update(list => list.filter(p => p.toLowerCase() !== name.toLowerCase()));
    } else {
      this.primary.update(list => [...list, name]);
    }
    this.skillsSaved.set(false);
  }

  onFile(ev: Event) {
    const file = (ev.target as HTMLInputElement).files?.[0];
    if (!file) return;
    const form = new FormData();
    form.append('file', file);
    this.uploadError.set('');
    this.http.post<any>(`${APP.apiBase}/resume/upload`, form).subscribe({
      next: res => { this.toast.info('Upload accepted — extracting…'); this.router.navigate(['/extraction', res.task_id]); },
      error: err => { this.uploadError.set(err.error?.detail || 'Upload failed.'); this.toast.error('Upload failed.'); },
    });
  }

  saveTitle() {
    this.http.put(`${APP.apiBase}/users/me/preferences`, { current_title: this.currentTitle || null }).subscribe({
      next: () => { this.titleSaved.set(true); this.toast.success('Title saved ✓'); },
    });
  }

  addSkill() {
    const name = this.newName.trim().replace(/\s+/g, ' ');
    if (!name) return;
    if (!this.skills().some(s => s.toLowerCase() === name.toLowerCase())) {
      this.skills.update(list => [...list, name]);
    }
    this.newName = ''; this.skillsSaved.set(false);
  }

  removeSkill(name: string) {
    this.skills.update(list => list.filter(s => s !== name));
    this.primary.update(list => list.filter(p => p.toLowerCase() !== name.toLowerCase()));
    this.skillsSaved.set(false);
  }

  saveSkills() {
    this.saving.set(true);
    // Keep primary list consistent with surviving skills
    const valid = this.primary().filter(p => this.skills().some(s => s.toLowerCase() === p.toLowerCase()));
    this.http.put<string[]>(`${APP.apiBase}/users/me/skills`, this.skills()).subscribe({
      next: list => {
        this.skills.set(list);
        this.http.put(`${APP.apiBase}/users/me/preferences`, { primary_skills: valid }).subscribe({
          next: () => { this.primary.set(valid); this.saving.set(false); this.skillsSaved.set(true); this.toast.success('Skills saved ✓'); },
          error: () => { this.saving.set(false); this.toast.error('Could not save skills.'); },
        });
      },
      error: () => this.saving.set(false),
    });
  }

  rescore() {
    this.rescoreMsg.set('Re-matching in background…');
    this.http.post(`${APP.apiBase}/jobs/rescore`, {}).subscribe({
      next: (r: any) => { this.rescoreMsg.set(r.detail || 'Started.'); this.toast.success('Re-matching started ✓'); },
      error: () => { this.rescoreMsg.set('Could not start re-matching.'); this.toast.error('Could not start re-matching.'); },
    });
  }
}
