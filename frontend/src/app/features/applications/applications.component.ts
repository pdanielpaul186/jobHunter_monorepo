import { Component, signal, OnInit, inject, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { APP, STATUS_TITLES } from '../../core/constants';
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
    <div class="jh-app-card group" (click)="openDetail(a)"
         draggable="true"
         (dragstart)="onDragStart($event, a)"
         (dragend)="onDragEnd()">
      <div class="flex justify-between items-start gap-2">
        <div class="font-medium leading-tight line-clamp-2" style="color:var(--jh-ink)">{{ a.job?.title }}</div>
        <span class="flex gap-1.5 items-center shrink-0">
          @if (a.duplicate_warning) { <span class="jh-warn" title="Resurfaced — already applied?">⚠</span> }
          @if (a.score !== null && a.score !== undefined) {
            <span class="jh-score" [class.jh-score-high]="a.score >= 70" [class.jh-score-mid]="a.score >= 40 && a.score < 70">{{ a.score }}%</span>
          }
        </span>
      </div>
      @if (a.duplicate_warning) {
        <div class="flex gap-1.5 mt-2" (click)="$event.stopPropagation()">
          <button class="jh-btn-small !text-xs" (click)="resolveWarning(a, false)">Apply again</button>
          <button class="jh-btn-small jh-btn-ghost !text-xs" (click)="resolveWarning(a, true)">Hide</button>
        </div>
      }
      <div class="text-xs mt-1.5 flex items-center gap-1.5 flex-wrap" style="color:var(--jh-gray)">
        <span class="jh-source !text-[0.68rem]" [class.jh-source-linkedin]="a.job?.source==='linkedin'" [class.jh-source-naukri]="a.job?.source==='naukri'">{{ a.job?.source }}</span>
        <span class="truncate">{{ a.job?.company }}</span>
      </div>
      <div class="flex gap-1 mt-2">
        <select class="jh-input !text-xs !py-1 !px-2 !w-auto flex-1" [value]="a.status" (click)="$event.stopPropagation()" (change)="moveViaSelect(a, $any($event.target).value)" [attr.aria-label]="'Move ' + a.job?.title">
          @for (opt of moveOptions(a.status); track opt) { <option [value]="opt">{{ statusTitle(opt) }}</option> }
        </select>
      </div>
      <p class="text-[0.68rem] mt-1 hidden sm:block" style="color:var(--jh-muted)">Drag or use menu to move • click for details</p>
    </div>
  </ng-template>

  <div class="p-4 max-w-[1600px] mx-auto">
    <div class="flex flex-wrap gap-3 justify-between items-start mb-4">
      <div>
        <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Applications</h1>
        <p class="text-sm" style="color:var(--jh-muted)">Kanban — drag or use the move menu. Counts deep-link from Dashboard.</p>
      </div>
      <div class="flex gap-2 items-center">
        <input class="jh-input !w-56" placeholder="Filter cards…" [(ngModel)]="q" (ngModelChange)="filterDirty.set(true)" />
        <button class="jh-btn-ghost !px-3" (click)="refresh()">Refresh</button>
      </div>
    </div>

    @if (loading()) {
      <div class="grid lg:grid-cols-5 gap-3">
        @for (i of [1,2,3,4,5]; track i) {
          <div class="border rounded-xl p-2 jh-drop-col"><div class="jh-skeleton h-4 w-1/2"></div><div class="jh-skeleton h-20 mt-2"></div><div class="jh-skeleton h-20 mt-2"></div></div>
        }
      </div>
    } @else {
      <div class="grid lg:grid-cols-5 gap-3 items-start">
      @for (col of visibleKanban(); track col.status) {
        <div class="border rounded-xl p-2 jh-drop-col min-w-0"
             [class.jh-drop-ok]="dragOverCol() === col.status && canDropOn(col.status)"
             (dragover)="onDragOver($event, col.status)"
             (dragleave)="onDragLeave()"
             (drop)="onDrop($event, col.status)">
          <h3 class="font-semibold text-sm flex items-center gap-2"><span class="capitalize">{{ col.title }}</span> <span class="text-xs px-1.5 py-0.5 rounded-full font-bold" style="background:var(--jh-line); color:var(--jh-gray)">{{ col.count }}</span></h3>
          @if (col.status === 'discovered') {
            <p class="text-[0.7rem] font-bold mt-2 tracking-wide" style="color:var(--jh-green)">▲ TOP MATCHES</p>
            @for (a of filterCards(col.topApps || []); track a.id) { <ng-container *ngTemplateOutlet="appCard; context: { a: a }"></ng-container> }
            @if (!filterCards(col.topApps || []).length && (col.topApps||[]).length) { <p class="text-xs mt-2" style="color:var(--jh-muted)">No matches for filter.</p> }
            <p class="text-[0.7rem] font-bold mt-3 tracking-wide" style="color:var(--jh-amber)">▼ ALSO WORTH A LOOK</p>
            @for (a of filterCards(col.restApps || []); track a.id) { <ng-container *ngTemplateOutlet="appCard; context: { a: a }"></ng-container> }
          } @else {
            @for (a of filterCards(col.applications); track a.id) { <ng-container *ngTemplateOutlet="appCard; context: { a: a }"></ng-container> }
            @if (!filterCards(col.applications).length && col.count) { <p class="text-xs mt-2" style="color:var(--jh-muted)">No matches for filter.</p> }
          }
          @if (!col.count) { <p class="text-xs mt-3 text-center py-4 border border-dashed rounded-lg" style="color:var(--jh-muted); border-color:var(--jh-line)">Empty</p> }
        </div>
      }
      </div>
    }
  </div>

  @if (selected()) {
    <div class="jh-modal-backdrop" (click)="closeDetail()">
      <div class="jh-modal max-h-[85vh] overflow-hidden flex flex-col p-0" (click)="$event.stopPropagation()">
        <div class="sticky top-0 z-10 px-6 py-4 border-b flex justify-between items-start gap-3" style="background:var(--jh-card); border-color:var(--jh-line)">
          <div class="min-w-0">
            <h2 class="text-lg font-extrabold leading-tight" style="color:var(--jh-ink)">{{ selected().job?.title }}</h2>
            <p class="text-sm mt-1 flex flex-wrap gap-2 items-center" style="color:var(--jh-gray)"><span class="jh-source" [class.jh-source-linkedin]="selected().job?.source==='linkedin'" [class.jh-source-naukri]="selected().job?.source==='naukri'">{{ selected().job?.source }}</span> {{ selected().job?.company }} • {{ selected().job?.location }}</p>
          </div>
          <button class="jh-btn-ghost shrink-0" (click)="closeDetail()">✕</button>
        </div>
        <div class="overflow-auto px-6 py-4 space-y-4">
          @if (selected().duplicate_warning) {
            <div class="rounded-xl p-3 flex flex-wrap gap-2 items-center" style="background:var(--jh-amber-soft); border:1px solid #fcd34d"><span class="text-sm font-medium" style="color:#92400e">⚠ This posting resurfaced — already applied.</span>
              <button class="jh-btn-small" (click)="resolveWarning(selected(), false); closeDetail()">Apply again</button>
              <button class="jh-btn-ghost !text-xs" (click)="resolveWarning(selected(), true); closeDetail()">Hide job</button>
            </div>
          }
          @if (selected().score !== null && selected().score !== undefined) {
            <div class="flex items-center gap-2">
              <span class="jh-score text-sm px-3 py-1" [class.jh-score-high]="selected().score >= 70" [class.jh-score-mid]="selected().score >= 40 && selected().score < 70">{{ selected().score }}% match</span>
              <span class="text-xs" style="color:var(--jh-muted)">({{ selected().matched_skills?.length || 0 }} of {{ (selected().matched_skills?.length||0)+(selected().missing_skills?.length||0) }} skills)</span>
              @if (selected().language_pass) { <span class="jh-tag jh-tag-primary !text-xs">Lang: {{ (selected().languages_matched||[]).join(', ') }}</span> }
            </div>
            <div>
              <h3 class="font-semibold text-sm mb-1">Matching skills</h3>
              <div class="flex gap-1.5 flex-wrap">@for (s of selected().matched_skills||[]; track s) { <span class="jh-tag">{{ s }}</span> } @empty { <span class="text-sm" style="color:var(--jh-muted)">None.</span> }</div>
            </div>
            <div>
              <h3 class="font-semibold text-sm mb-1">Missing skills</h3>
              <div class="flex gap-1.5 flex-wrap">@for (s of selected().missing_skills||[]; track s) { <span class="jh-tag jh-tag-amber">{{ s }}</span> } @empty { <span class="text-sm" style="color:var(--jh-muted)">None — full match.</span> }</div>
            </div>
          }
          <div class="flex flex-wrap gap-2 text-xs" style="color:var(--jh-muted)">
            @if (selected().applied_at) { <span>Applied {{ selected().applied_at | date:'mediumDate' }}</span> }
            @if (selected().interview_scheduled_at) { <span>· Interview {{ selected().interview_scheduled_at | date:'medium' }}</span> }
            @if (selected().offer_received_at) { <span>· Offer {{ selected().offer_received_at | date:'mediumDate' }}</span> }
            @if (selected().rejected_at) { <span>· Rejected {{ selected().rejected_at | date:'mediumDate' }}</span> }
            @if (selected().job_url) { <span>· <a [href]="selected().job.job_url" target="_blank" class="underline" style="color:var(--jh-blue)">Open posting →</a></span> }
          </div>
          <div>
            <h3 class="font-semibold text-sm mb-1">Description</h3>
            <p class="text-sm leading-relaxed whitespace-pre-wrap" style="color:var(--jh-gray)">{{ selected().job?.description || '—' }}</p>
            @if (selected().job?.requirements) { <h3 class="font-semibold text-sm mt-3 mb-1">Requirements</h3><p class="text-sm leading-relaxed whitespace-pre-wrap" style="color:var(--jh-gray)">{{ selected().job?.requirements }}</p> }
          </div>
          @if (selected().notes) { <div><h3 class="font-semibold text-sm mb-1">Notes</h3><p class="text-sm whitespace-pre-wrap" style="color:var(--jh-gray)">{{ selected().notes }}</p></div> }
          @if (selected().status === 'discovered' || selected().status === 'archived') {
            <button class="jh-btn-danger jh-btn-small" (click)="dismissSelected()">Dismiss job ✕</button>
          } @else {
            <p class="text-xs" style="color:var(--jh-muted)">Dismiss unavailable once engaged — move or archive instead.</p>
          }
        </div>
      </div>
    </div>
  }
  `,
})
export class ApplicationsComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  kanban = signal<any[]>([]);
  selected = signal<any>(null);
  dragged = signal<any>(null);
  dragOverCol = signal<string | null>(null);
  loading = signal(true);
  q = '';
  filterDirty = signal(false);

  ngOnInit() {
    this.route.queryParams.subscribe(p => {
      if (p['status']) this.toast.info(`Filtered to ${p['status']} — use the board to move cards.`);
    });
    this.refresh();
  }

  visibleKanban = computed(() => this.kanban());

  filterCards(list: any[]): any[] {
    const qq = this.q.trim().toLowerCase();
    if (!qq) return list;
    return list.filter((a:any) => `${a.job?.title} ${a.job?.company} ${a.job?.location}`.toLowerCase().includes(qq));
  }

  statusTitle(s: string) { return STATUS_TITLES[s] || s; }
  moveOptions(status: string) { return [status, ...(NEXT_STATES[status]||[])]; }

  moveViaSelect(a: any, next: string) {
    if (next === a.status) return;
    if (!NEXT_STATES[a.status]?.includes(next)) { this.toast.error('Transition not allowed.'); return; }
    this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: next }).subscribe({
      next: () => { this.refresh(); this.toast.success(`Moved to ${next} ✓`); },
      error: () => this.toast.error('Move failed.'),
    });
  }

  refresh() {
    this.loading.set(true);
    this.http.get<any[]>(`${APP.apiBase}/applications/kanban`).subscribe({
      next: k => {
        for (const col of k||[]) if (col.status==='discovered') {
          const sorted=[...(col.applications||[])].sort((x:any,y:any)=>(y.score||0)-(x.score||0));
          col.topApps=sorted.filter((a:any)=>(a.score||0)>=70);
          col.restApps=sorted.filter((a:any)=>(a.score||0)<70);
        }
        this.kanban.set(k||[]);
        this.loading.set(false);
      },
      error: () => this.loading.set(false),
    });
  }

  nextStates(s: string): string[] { return NEXT_STATES[s]||[]; }
  onDragStart(ev: DragEvent, a:any) { this.dragged.set(a); ev.dataTransfer?.setData('text/plain', a.id); }
  onDragEnd() { this.dragged.set(null); this.dragOverCol.set(null); }
  onDragOver(ev: DragEvent, col:string) { ev.preventDefault(); this.dragOverCol.set(col); }
  onDragLeave() { this.dragOverCol.set(null); }
  canDropOn(col:string): boolean { const a=this.dragged(); return !!a && a.status!==col && this.nextStates(a.status).includes(col); }
  onDrop(ev: DragEvent, col:string) {
    ev.preventDefault(); const a=this.dragged(); this.dragOverCol.set(null);
    if (!a || !this.canDropOn(col)) { this.dragged.set(null); return; }
    this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: col }).subscribe({
      next: () => { this.dragged.set(null); this.refresh(); this.toast.success(`Moved to ${col} ✓`); },
      error: () => { this.dragged.set(null); this.toast.error('Move failed.'); },
    });
  }

  openDetail(a:any) { this.selected.set(a); }
  closeDetail() { this.selected.set(null); }

  dismissSelected() {
    const s=this.selected(); if (!s?.job?.id) return;
    this.http.post(`${APP.apiBase}/jobs/${s.job.id}/dismiss`, {}).subscribe({
      next: () => { this.closeDetail(); this.refresh(); this.toast.success('Dismissed ✓'); },
      error: () => this.toast.error('Could not dismiss.'),
    });
  }

  resolveWarning(a:any, hide:boolean) {
    if (hide) this.http.post(`${APP.apiBase}/jobs/${a.job?.id}/dismiss`, {}).subscribe({ next: ()=>{ this.refresh(); this.toast.success('Hidden ✓'); }, error: ()=>this.toast.error('Could not hide.')});
    else this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: a.status, duplicate_warning:false }).subscribe({ next: ()=>{ this.refresh(); this.toast.success('Kept ✓'); }, error: ()=>this.toast.error('Could not update.')});
  }
}
