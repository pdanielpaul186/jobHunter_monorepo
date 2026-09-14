import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

const NEXT_STATES: Record<string, string[]> = {
  discovered: ['applied', 'archived'],
  applied: ['interview', 'rejected', 'archived'],
  interview: ['offered', 'rejected', 'archived'],
  offered: ['archived'],
  rejected: ['archived'],
  archived: [],
};

@Component({
  selector: 'app-applications',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
  <ng-template #appCard let-a="a">
    <div class="jh-app-card" (click)="openDetail(a)"
         draggable="true"
         (dragstart)="onDragStart($event, a)"
         (dragend)="onDragEnd()">
      <div class="flex justify-between items-center">
        <div class="font-medium">{{ a.job?.title }}</div>
        <span class="flex gap-2 items-center">
          @if (a.duplicate_warning) { <span class="jh-warn" title="This posting resurfaced — already applied?">⚠ applied?</span> }
          @if (a.score !== null && a.score !== undefined) {
            <span class="jh-score" [class.jh-score-high]="a.score >= 70">{{ a.score }}%</span>
          }
        </span>
      </div>
      @if (a.duplicate_warning) {
        <div class="flex gap-2 mt-2" (click)="$event.stopPropagation()">
          <button class="jh-btn-small" (click)="resolveWarning(a, false)">Apply again ✓</button>
          <button class="jh-btn-small" (click)="resolveWarning(a, true)">Hide job</button>
        </div>
      }
      <div class="text-gray-600 text-sm"><span class="jh-source jh-source-{{ a.job?.source }}">{{ a.job?.source }}</span> {{ a.job?.company }} • {{ a.job?.location }}</div>
      <p class="text-xs text-gray-500 mt-1">Drag to another column to move • click for details</p>
    </div>
  </ng-template>
  <div class="p-4">
    <h1 class="text-2xl font-bold mb-4">Applications Kanban</h1>
    @if (loading()) {
      <div class="grid md:grid-cols-5 gap-3">
        @for (i of [1,2,3,4,5]; track i) {
          <div class="border rounded p-2 jh-drop-col">
            <div class="jh-skeleton jh-skeleton-text" style="width:60%"></div>
            <div class="jh-skeleton jh-skeleton-card mt-2"></div>
            <div class="jh-skeleton jh-skeleton-card mt-2"></div>
          </div>
        }
      </div>
    } @else {
      <div class="grid md:grid-cols-5 gap-3">
      @for (col of kanban(); track col.status) {
        <div class="border rounded p-2 jh-drop-col"
             [class.jh-drop-ok]="dragOverCol() === col.status && canDropOn(col.status)"
             (dragover)="onDragOver($event, col.status)"
             (dragleave)="onDragLeave()"
             (drop)="onDrop($event, col.status)">
          <h3 class="font-semibold capitalize">{{ col.title }} ({{ col.count }})</h3>
          @if (col.status === 'discovered') {
            <p class="text-xs font-semibold mt-2" style="color:var(--jh-green)">▲ Top matches</p>
            @for (a of col.topApps || []; track a.id) {
              <ng-container *ngTemplateOutlet="appCard; context: { $implicit: a, a: a }"></ng-container>
            }
            <p class="text-xs font-semibold mt-2" style="color:var(--jh-amber)">▼ Also worth a look</p>
            @for (a of col.restApps || []; track a.id) {
              <ng-container *ngTemplateOutlet="appCard; context: { $implicit: a, a: a }"></ng-container>
            }
          } @else {
            @for (a of col.applications; track a.id) {
              <ng-container *ngTemplateOutlet="appCard; context: { $implicit: a, a: a }"></ng-container>
            }
          }
        </div>
      }
      </div>
    }
  </div>

  @if (selected()) {
    <div class="jh-modal-backdrop" (click)="closeDetail()">
      <div class="jh-modal" (click)="$event.stopPropagation()">
        <div class="flex justify-between items-center mb-2">
          <h2 class="text-2xl font-bold">{{ selected().job?.title }}</h2>
          <button class="jh-btn-small" (click)="closeDetail()">✕ Close</button>
        </div>
        <p class="text-gray-500 mb-2"><span class="jh-source jh-source-{{ selected().job?.source }}">{{ selected().job?.source }}</span> {{ selected().job?.company }} • {{ selected().job?.location }}</p>
        @if (selected().duplicate_warning) {
          <p class="mb-2"><span class="jh-warn">⚠ This posting resurfaced — you've already applied. Apply again, or hide it.</span></p>
          <div class="flex gap-2 mb-2">
            <button class="jh-btn-small" (click)="resolveWarning(selected(), false); closeDetail()">Apply again ✓</button>
            <button class="jh-btn-small" (click)="resolveWarning(selected(), true); closeDetail()">Hide job</button>
          </div>
        }
        @if (selected().score !== null && selected().score !== undefined) {
          @if (selected().language_pass) { <p class="mb-2"><span class="jh-tag jh-tag-primary">Passed on language: {{ (selected().languages_matched || []).join(', ') }}</span></p> }
          <p class="mb-2"><strong>Match: {{ selected().score }}%</strong>
            <span class="text-sm text-gray-500">({{ selected().matched_skills?.length || 0 }} of {{ (selected().matched_skills?.length || 0) + (selected().missing_skills?.length || 0) }} skills)</span>
          </p>
          <h3 class="font-semibold">Matching skills</h3>
          <div class="flex gap-2 mb-2" style="flex-wrap:wrap">
            @for (s of selected().matched_skills || []; track s) { <span class="jh-tag">{{ s }}</span> }
            @empty { <span class="text-sm text-gray-500">None.</span> }
          </div>
          <h3 class="font-semibold">Missing skills</h3>
          <div class="flex gap-2 mb-2" style="flex-wrap:wrap">
            @for (s of selected().missing_skills || []; track s) { <span class="jh-tag" style="background:#fef3c7;color:var(--jh-amber);border-color:#fde68a">{{ s }}</span> }
            @empty { <span class="text-sm text-gray-500">None — full match.</span> }
          </div>
        }
        <h3 class="font-semibold">Description</h3>
        <p class="text-sm mb-2" style="white-space:pre-wrap">{{ selected().job?.description || '—' }}</p>
        @if (selected().job?.requirements) {
          <h3 class="font-semibold">Requirements</h3>
          <p class="text-sm mb-2" style="white-space:pre-wrap">{{ selected().job?.requirements }}</p>
        }
        @if (selected().job?.job_url) {
          <p class="mt-2"><a [href]="selected().job.job_url" target="_blank" class="text-blue-600 underline">Open original posting →</a></p>
        }
        @if (selected().notes) {
          <h3 class="font-semibold mt-2">Notes</h3>
          <p class="text-sm">{{ selected().notes }}</p>
        }
        @if (selected().status === 'discovered' || selected().status === 'archived') {
          <div class="flex gap-2 mt-2">
            <button class="jh-btn-danger jh-btn-small" (click)="dismissSelected()">Dismiss job ✕</button>
          </div>
        } @else {
          <p class="text-xs text-gray-500 mt-2">Dismiss unavailable once engaged — move or archive this card instead.</p>
        }
      </div>
    </div>
  }
  `,
})
export class ApplicationsComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  kanban = signal<any[]>([]);
  selected = signal<any>(null);
  dragged = signal<any>(null);
  dragOverCol = signal<string | null>(null);
  loading = signal(true);

  ngOnInit() { this.refresh(); }
  refresh() {
    this.loading.set(true);
    this.http.get<any[]>(`${APP.apiBase}/applications/kanban`).subscribe({
      next: k => {
        for (const col of k || []) {
          if (col.status === 'discovered') {
            const sorted = [...(col.applications || [])].sort((x: any, y: any) => (y.score || 0) - (x.score || 0));
            col.topApps = sorted.filter((a: any) => (a.score || 0) >= 70);
            col.restApps = sorted.filter((a: any) => (a.score || 0) < 70);
          }
        }
        this.kanban.set(k || []);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  nextStates(status: string): string[] { return NEXT_STATES[status] || []; }

  onDragStart(ev: DragEvent, a: any) {
    this.dragged.set(a);
    ev.dataTransfer?.setData('text/plain', a.id);
  }
  onDragEnd() { this.dragged.set(null); this.dragOverCol.set(null); }
  onDragOver(ev: DragEvent, colStatus: string) {
    ev.preventDefault();
    this.dragOverCol.set(colStatus);
  }
  onDragLeave() { this.dragOverCol.set(null); }
  canDropOn(colStatus: string): boolean {
    const a = this.dragged();
    return !!a && a.status !== colStatus && this.nextStates(a.status).includes(colStatus);
  }
  onDrop(ev: DragEvent, colStatus: string) {
    ev.preventDefault();
    const a = this.dragged();
    this.dragOverCol.set(null);
    if (!a || !this.canDropOn(colStatus)) { this.dragged.set(null); return; }
    this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: colStatus }).subscribe({
      next: () => { this.dragged.set(null); this.refresh(); this.toast.success(`Moved to ${colStatus} ✓`); },
      error: () => { this.dragged.set(null); this.toast.error('Move failed — transition not allowed.'); },
    });
  }

  openDetail(a: any) { this.selected.set(a); }
  closeDetail() { this.selected.set(null); }

  dismissSelected() {
    const s = this.selected();
    if (!s?.job?.id) return;
    this.http.post(`${APP.apiBase}/jobs/${s.job.id}/dismiss`, {}).subscribe({
      next: () => { this.closeDetail(); this.refresh(); this.toast.success('Job dismissed — hidden everywhere ✓'); },
      error: () => this.toast.error('Could not dismiss.'),
    });
  }

  resolveWarning(a: any, hide: boolean) {
    if (hide) {
      this.http.post(`${APP.apiBase}/jobs/${a.job?.id}/dismiss`, {}).subscribe({
        next: () => { this.refresh(); this.toast.success('Job hidden ✓'); },
        error: () => this.toast.error('Could not hide.'),
      });
    } else {
      this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: a.status, duplicate_warning: false }).subscribe({
        next: () => { this.refresh(); this.toast.success('Kept — will apply again ✓'); },
        error: () => this.toast.error('Could not update.'),
      });
    }
  }
}
