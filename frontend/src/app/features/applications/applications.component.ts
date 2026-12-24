import { Component, signal, OnInit, inject, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { HttpClient } from '@angular/common/http';
import { APP, STATUS_TITLES } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

const NEXT_STATES: Record<string, string[]> = {
  discovered: ['applied', 'archived'],
  applied: ['interview', 'rejected', 'archived'],
  interview: ['applied', 'offered', 'rejected', 'archived'],
  offered: ['applied', 'interview', 'archived'],
  rejected: ['applied', 'interview', 'archived'],
  archived: ['discovered', 'applied', 'interview', 'offered', 'rejected'],
};

@Component({
  selector: 'app-applications',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
  <ng-template #appCard let-a="a">
    @if (a.status === 'discovered') {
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
          @if (a.job?.location) { <span class="truncate">• {{ a.job.location }}</span> }
        </div>
        @if (a.job?.job_url) {
          <a [href]="a.job.job_url" target="_blank" rel="noopener noreferrer" (click)="$event.stopPropagation()" class="inline-flex items-center gap-1 text-xs font-semibold mt-1.5 underline hover:no-underline" style="color:var(--jh-blue)" title="Open original posting">Open posting ↗</a>
        }
        <div class="flex gap-1 mt-2">
          <select class="jh-input !text-xs !py-1 !px-2 !w-auto flex-1" [value]="a.status" (click)="$event.stopPropagation()" (change)="moveViaSelect(a, $any($event.target).value)" [attr.aria-label]="'Move ' + a.job?.title">
            @for (opt of moveOptions(a.status); track opt) { <option [value]="opt">{{ statusTitle(opt) }}</option> }
          </select>
        </div>
        <p class="text-[0.68rem] mt-1 hidden sm:block" style="color:var(--jh-muted)">Drag or use menu to move • click for details</p>
      </div>
    } @else {
      <div class="jh-app-card !p-2.5 !py-2 group cursor-pointer" (click)="openDetail(a)"
           draggable="true"
           (dragstart)="onDragStart($event, a)"
           (dragend)="onDragEnd()"
           title="{{ a.job?.title }} — {{ a.job?.company }}">
        <div class="font-medium text-[0.84rem] leading-tight line-clamp-2" style="color:var(--jh-ink)">{{ a.job?.title }}</div>
        <div class="text-[0.72rem] truncate mt-0.5" style="color:var(--jh-gray)">{{ a.job?.company }}</div>
      </div>
    }
  </ng-template>

  <div class="p-4 max-w-[1600px] mx-auto">
    <div class="flex flex-wrap gap-3 justify-between items-start mb-4">
      <div>
        <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Applications</h1>
        <p class="text-sm" style="color:var(--jh-muted)">Track across stages — Kanban for drag-drop, Table for scale, Timeline for history.</p>
      </div>
      <div class="flex gap-2 items-center flex-wrap">
        <div class="flex p-1 rounded-xl" style="background:var(--jh-line)">
          <button class="px-3 py-1.5 rounded-lg text-sm font-semibold" [style.background]="viewMode()==='kanban' ? 'var(--jh-card)' : 'transparent'" [style.boxShadow]="viewMode()==='kanban' ? 'var(--jh-shadow)' : 'none'" [style.color]="viewMode()==='kanban' ? 'var(--jh-ink)' : 'var(--jh-gray)'" (click)="setView('kanban')">Kanban</button>
          <button class="px-3 py-1.5 rounded-lg text-sm font-semibold" [style.background]="viewMode()==='table' ? 'var(--jh-card)' : 'transparent'" [style.boxShadow]="viewMode()==='table' ? 'var(--jh-shadow)' : 'none'" [style.color]="viewMode()==='table' ? 'var(--jh-ink)' : 'var(--jh-gray)'" (click)="setView('table')">Table</button>
        </div>
        <input class="jh-input !w-48" placeholder="Search title/company…" [(ngModel)]="q" (ngModelChange)="onSearchChange()" />
        <button class="jh-btn-ghost !px-3" (click)="refresh()">Refresh</button>
      </div>
    </div>

    <div class="grid gap-3 grid-cols-2 lg:grid-cols-4 mb-4">
      <button class="jh-card jh-stat text-center" [class.jh-stat-selected]="todayTab()==='applied'" (click)="toggleTodayTab('applied')">
        <div class="jh-stat-num">{{ todayStats().applied_today }}</div>
        <div class="jh-stat-label">Jobs applied today</div>
      </button>
      <button class="jh-card jh-stat text-center" [class.jh-stat-selected]="todayTab()==='naukri'" (click)="toggleTodayTab('naukri')">
        <div class="jh-stat-num">{{ todayStats().naukri_applied_today }}</div>
        <div class="jh-stat-label">Naukri jobs applied today</div>
      </button>
      <button class="jh-card jh-stat text-center" [class.jh-stat-selected]="todayTab()==='linkedin'" (click)="toggleTodayTab('linkedin')">
        <div class="jh-stat-num">{{ todayStats().linkedin_applied_today }}</div>
        <div class="jh-stat-label">LinkedIn jobs applied today</div>
      </button>
      <button class="jh-card jh-stat jh-stat-action text-center" [class.jh-stat-selected]="todayTab()==='discovered'" (click)="toggleTodayTab('discovered')">
        <div class="jh-stat-num">{{ todayStats().discovered_today }}</div>
        <div class="jh-stat-label">Jobs in discovered state today</div>
      </button>
    </div>

    @if (viewMode()==='kanban') {
      @if (loading()) {
        <div class="grid gap-3" [ngClass]="showArchived() ? 'lg:grid-cols-6' : 'lg:grid-cols-5'">
          @for (i of [1,2,3,4,5]; track i) {
            <div class="border rounded-xl p-2 jh-drop-col"><div class="jh-skeleton h-4 w-1/2"></div><div class="jh-skeleton h-20 mt-2"></div><div class="jh-skeleton h-20 mt-2"></div></div>
          }
        </div>
      } @else {
        <div class="grid gap-3 items-start" [ngClass]="showArchived() ? 'lg:grid-cols-6' : 'lg:grid-cols-5'">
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
        @if (!showArchived() && hasArchivedJobs()) {
          <div class="mt-3 flex flex-wrap gap-2 items-center text-sm px-3 py-2 rounded-xl border" style="background:var(--jh-blue-soft); border-color:#c7d2fe; color:var(--jh-blue)">
            <span>Archived ({{ archivedCount() }} jobs) is hidden.</span>
            <a routerLink="/settings" class="underline font-semibold">Enable in Settings →</a>
          </div>
        }
      }
    } @else {
      <div class="jh-card p-0 overflow-hidden">
        <div class="flex flex-wrap gap-2 p-3 border-b items-center" style="border-color:var(--jh-line)">
          <select class="jh-input !w-auto !text-sm" [(ngModel)]="tableStatus" (ngModelChange)="loadTable(1)">
            <option value="">All statuses</option>
            @for (s of statusOptions; track s) { <option [value]="s">{{ statusTitle(s) }}</option> }
          </select>
          <select class="jh-input !w-auto !text-sm" [(ngModel)]="tableCompany" (ngModelChange)="loadTable(1)">
            <option value="">All companies</option>
            @for (c of companyOptions(); track c) { <option [value]="c">{{ c }}</option> }
          </select>
          <select class="jh-input !w-auto !text-sm" [(ngModel)]="tableSort" (ngModelChange)="loadTable(1)">
            <option value="updated">Updated ↓</option>
            <option value="created">Created ↓</option>
            <option value="score">Score ↓</option>
            <option value="company">Company A-Z</option>
          </select>
          <span class="text-xs ml-auto" style="color:var(--jh-muted)">{{ tableTotal() }} total · page {{ tablePage() }}</span>
        </div>
        @if (tableLoading()) {
          <div class="p-4 space-y-2"><div class="jh-skeleton h-6 w-full"></div><div class="jh-skeleton h-6 w-full"></div><div class="jh-skeleton h-6 w-full"></div></div>
        } @else if (tableApps().length) {
          <div class="overflow-auto">
            <table class="jh-table min-w-[720px]">
              <thead><tr><th>Title</th><th>Company</th><th>Source</th><th>Score</th><th>Status</th><th>Updated</th><th></th></tr></thead>
              <tbody>
                @for (a of tableApps(); track a.id) {
                  <tr class="cursor-pointer" (click)="openDetail(a)">
                    <td class="font-medium max-w-[22rem] truncate" style="color:var(--jh-ink)">{{ a.job?.title }}</td>
                    <td class="truncate max-w-[10rem]">{{ a.job?.company }}</td>
                    <td><span class="jh-source !text-[0.68rem]" [class.jh-source-linkedin]="a.job?.source==='linkedin'" [class.jh-source-naukri]="a.job?.source==='naukri'">{{ a.job?.source }}</span></td>
                    <td>@if (a.score !== null && a.score !== undefined) { <span class="jh-score !text-xs" [class.jh-score-high]="a.score>=70" [class.jh-score-mid]="a.score>=40 && a.score<70">{{ a.score }}%</span> } @else { <span class="text-xs" style="color:var(--jh-muted)">—</span> }</td>
                    <td><span class="text-xs px-2 py-1 rounded-full font-semibold capitalize" style="background:var(--jh-line)">{{ statusTitle(a.status) }}</span></td>
                    <td class="text-xs whitespace-nowrap" style="color:var(--jh-muted)">{{ a.updated_at | date:'shortDate' }}</td>
                    <td class="text-right"><button class="jh-btn-ghost !text-xs !px-2 !py-1" (click)="$event.stopPropagation(); openDetail(a)">View</button></td>
                  </tr>
                }
              </tbody>
            </table>
          </div>
          @if (tableTotal() > tablePageSize) {
            <div class="flex justify-center gap-2 p-3 border-t" style="border-color:var(--jh-line)">
              <button class="jh-btn-ghost !px-3 !py-1 !text-sm" [disabled]="tablePage()===1" (click)="loadTable(tablePage()-1)">‹ Prev</button>
              <span class="text-sm px-3 py-1" style="color:var(--jh-muted)">{{ tablePage() }} / {{ Math.ceil(tableTotal()/tablePageSize) }}</span>
              <button class="jh-btn-ghost !px-3 !py-1 !text-sm" [disabled]="tablePage()*tablePageSize >= tableTotal()" (click)="loadTable(tablePage()+1)">Next ›</button>
            </div>
          }
        } @else {
          <div class="p-8 text-center border-dashed"><p class="font-medium" style="color:var(--jh-ink)">No applications</p><p class="text-sm" style="color:var(--jh-muted)">Try clearing filters or move jobs from Discovered.</p></div>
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
            @if (selected().job?.job_url) {
              <a [href]="selected().job.job_url" target="_blank" rel="noopener noreferrer" class="inline-flex mt-2 text-sm font-medium underline" style="color:var(--jh-blue)">Open original posting →</a>
            }
          </div>
          <button class="jh-btn-ghost shrink-0" (click)="closeDetail()">✕</button>
        </div>
        <div class="overflow-auto px-6 py-4 space-y-4">
          <div class="border rounded-xl p-3 flex flex-wrap gap-2 items-center" style="border-color:var(--jh-line); background:color-mix(in srgb, var(--jh-bg) 70%, var(--jh-card))">
            <span class="text-sm font-semibold" style="color:var(--jh-ink)">Status: {{ statusTitle(selected().status) }}</span>
            @if (nextStates(selected().status).length) {
              <select class="jh-input !text-sm !py-1.5 !px-3 !w-auto flex-1 min-w-[10rem]" [value]="selected().status" (change)="moveFromModal($any($event.target).value)" [disabled]="modalMoving()">
                @for (opt of moveOptions(selected().status); track opt) { <option [value]="opt">{{ statusTitle(opt) }}{{ opt === selected().status ? ' (current)' : '' }}</option> }
              </select>
              @if (modalMoving()) { <span class="text-xs" style="color:var(--jh-muted)">Moving…</span> } @else { <span class="text-xs" style="color:var(--jh-muted)">Change while open</span> }
            } @else {
              <span class="text-xs px-2 py-1 rounded-full font-bold" style="background:var(--jh-line); color:var(--jh-muted)">No further moves</span>
            }
          </div>
          @if (timelineLoading()) {
            <div class="jh-skeleton h-16 w-full"></div>
          } @else if (timeline().length) {
            <div class="border rounded-xl p-3" style="border-color:var(--jh-line)">
              <h3 class="font-semibold text-sm mb-2">Timeline</h3>
              <div class="space-y-2">
                @for (h of timeline(); track h.id) {
                  <div class="flex gap-3 items-start">
                    <div class="w-2 h-2 rounded-full mt-1.5 shrink-0" style="background:var(--jh-blue)"></div>
                    <div class="flex-1 min-w-0">
                      <div class="text-sm"><span class="font-semibold capitalize">{{ h.from_status || 'created' }}</span> → <span class="font-semibold capitalize" style="color:var(--jh-blue)">{{ h.to_status }}</span> <span class="text-xs" style="color:var(--jh-muted)">· {{ h.changed_at | date:'short' }}</span></div>
                      @if (h.note) { <div class="text-xs" style="color:var(--jh-gray)">{{ h.note }}</div> }
                    </div>
                  </div>
                }
              </div>
            </div>
          }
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
          </div>
          @if (selected().status === 'discovered' || selected().status === 'archived') {
            <div class="grid gap-2 pt-1 border-t" [ngClass]="selected().status === 'discovered' ? 'grid-cols-1 sm:grid-cols-2' : 'grid-cols-1'" style="border-color:var(--jh-line)">
              @if (selected().status === 'discovered') {
                <button type="button" class="jh-btn-bar" (click)="markAppliedSelected()" [disabled]="modalMoving()">Mark applied ✓</button>
              }
              <button type="button" class="jh-btn-bar jh-btn-danger" (click)="dismissSelected()" [disabled]="modalMoving()">Dismiss job ✕</button>
            </div>
          }
          <div>
            <h3 class="font-semibold text-sm mb-1">Description</h3>
            <p class="text-sm leading-relaxed whitespace-pre-wrap" style="color:var(--jh-gray)">{{ selected().job?.description || '—' }}</p>
            @if (selected().job?.requirements) { <h3 class="font-semibold text-sm mt-3 mb-1">Requirements</h3><p class="text-sm leading-relaxed whitespace-pre-wrap" style="color:var(--jh-gray)">{{ selected().job?.requirements }}</p> }
          </div>
          @if (selected().notes) { <div><h3 class="font-semibold text-sm mb-1">Notes</h3><p class="text-sm whitespace-pre-wrap" style="color:var(--jh-gray)">{{ selected().notes }}</p></div> }
          @if (selected().status !== 'discovered' && selected().status !== 'archived') {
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
  showArchived = signal(false);
  modalMoving = signal(false);
  viewMode = signal<'kanban'|'table'>((localStorage.getItem('jh-app-view') as any) || 'kanban');
  Math = Math;
  statusOptions = ['discovered','applied','interview','offered','rejected','archived'];
  tableApps = signal<any[]>([]);
  tableTotal = signal(0);
  tablePage = signal(1);
  tablePageSize = 20;
  tableStatus = '';
  tableCompany = '';
  tableSort = 'updated';
  tableLoading = signal(false);
  timeline = signal<any[]>([]);
  timelineLoading = signal(false);
  todayTab = signal<'applied'|'naukri'|'linkedin'|'discovered'|null>(null);
  todayStats = signal({
    applied_today: 0,
    naukri_applied_today: 0,
    linkedin_applied_today: 0,
    discovered_today: 0,
    day_start: '',
    day_end: '',
  });

  ngOnInit() {
    this.route.queryParams.subscribe(p => {
      if (p['status']) this.toast.info(`Filtered to ${p['status']} — use the board to move cards.`);
    });
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({
      next: u => this.showArchived.set(!!u.preferences?.show_archived),
      error: () => {},
    });
    this.refresh();
    this.loadTable(1);
  }

  setView(m: 'kanban'|'table') { this.viewMode.set(m); localStorage.setItem('jh-app-view', m); if(m==='table') this.loadTable(1); else this.refresh(); }
  onSearchChange() { if(this.viewMode()==='table') this.loadTable(1); }

  toggleTodayTab(tab: 'applied'|'naukri'|'linkedin'|'discovered') {
    this.todayTab.set(this.todayTab() === tab ? null : tab);
    if (this.viewMode() === 'table') this.loadTable(1);
  }

  parseUtc(value?: string | null): number {
    if (!value) return NaN;
    const raw = value.trim();
    const hasZone = /Z$|[+-]\d{2}:\d{2}$/.test(raw);
    return new Date(hasZone ? raw : `${raw}Z`).getTime();
  }

  inTodayWindow(value?: string | null): boolean {
    if (!value) return false;
    const start = this.todayStats().day_start;
    const end = this.todayStats().day_end;
    if (!start || !end) return false;
    const t = this.parseUtc(value);
    return t >= this.parseUtc(start) && t < this.parseUtc(end);
  }

  matchesTodayTab(a: any): boolean {
    const tab = this.todayTab();
    if (!tab) return true;
    if (!this.showArchived() && a.status === 'archived') return false;
    if (tab === 'discovered') return a.status === 'discovered' && this.inTodayWindow(a.created_at);
    if (!this.inTodayWindow(a.applied_at)) return false;
    if (tab === 'naukri') return a.job?.source === 'naukri';
    if (tab === 'linkedin') return a.job?.source === 'linkedin';
    return true;
  }

  visibleKanban = computed(() => {
    const all = this.kanban();
    const cols = this.showArchived() ? all : all.filter(c => c.status !== 'archived');
    if (!this.todayTab()) return cols;
    return cols.map(col => {
      const applications = (col.applications || []).filter((a: any) => this.matchesTodayTab(a));
      const next: any = { ...col, applications, count: applications.length };
      if (col.status === 'discovered') {
        const sorted = [...applications].sort((x: any, y: any) => (y.score || 0) - (x.score || 0));
        next.topApps = sorted.filter((a: any) => (a.score || 0) >= 70);
        next.restApps = sorted.filter((a: any) => (a.score || 0) < 70);
      }
      return next;
    });
  });
  hasArchivedJobs(): boolean { const c = this.kanban().find(x => x.status === 'archived'); return !!c && c.count > 0; }
  archivedCount(): number { return this.kanban().find(c => c.status === 'archived')?.count || 0; }

  companyOptions = computed(() => {
    const includeArch = this.showArchived();
    const set = new Set<string>();
    for (const col of this.kanban()) {
      if (!includeArch && col.status === 'archived') continue;
      for (const a of col.applications || []) {
        if (a.job?.company) set.add(a.job.company);
      }
    }
    return [...set].sort((a, b) => a.localeCompare(b));
  });

  filterCards(list: any[]): any[] {
    const qq = this.q.trim().toLowerCase();
    const scoped = (list || []).filter((a: any) => this.matchesTodayTab(a));
    if (!qq) return scoped;
    return scoped.filter((a:any) => `${a.job?.title} ${a.job?.company} ${a.job?.location}`.toLowerCase().includes(qq));
  }

  statusTitle(s: string) { return STATUS_TITLES[s] || s; }
  moveOptions(status: string) { return [status, ...(NEXT_STATES[status]||[])]; }

  moveViaSelect(a: any, next: string) {
    if (next === a.status) return;
    if (!NEXT_STATES[a.status]?.includes(next)) { this.toast.error('Transition not allowed.'); return; }
    this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: next }).subscribe({
      next: () => { this.refresh(); this.loadTable(this.tablePage()); this.toast.success(`Moved to ${next} ✓`); },
      error: () => this.toast.error('Move failed.'),
    });
  }

  markAppliedSelected() {
    const cur = this.selected();
    if (!cur || cur.status !== 'discovered') return;
    this.moveFromModal('applied');
  }

  moveFromModal(next: string) {
    const cur = this.selected();
    if (!cur || next === cur.status) return;
    if (!NEXT_STATES[cur.status]?.includes(next)) { this.toast.error('Transition not allowed.'); return; }
    this.modalMoving.set(true);
    this.http.patch(`${APP.apiBase}/applications/${cur.id}`, { status: next }).subscribe({
      next: () => {
        this.selected.update(v => v ? { ...v, status: next } : v);
        this.modalMoving.set(false);
        this.refresh();
        this.loadTable(this.tablePage());
        this.loadTimeline(cur.id);
        this.toast.success(`Moved to ${this.statusTitle(next)} ✓`);
        if (next === 'archived' && !this.showArchived()) this.toast.info('Archived — enable Show archived in Settings to view.');
      },
      error: () => { this.modalMoving.set(false); this.toast.error('Move failed.'); },
    });
  }

  loadTable(page=1) {
    this.tablePage.set(page);
    this.tableLoading.set(true);
    const params:any={page, page_size: this.tablePageSize, sort: this.tableSort};
    if(this.tableStatus) params.status=this.tableStatus;
    if(this.tableCompany) params.company=this.tableCompany;
    if(this.q.trim()) params.search=this.q.trim();
    if(this.todayTab()) params.today=this.todayTab();
    // hide archived in table unless explicitly filtered or showArchived
    if(!this.tableStatus && !this.showArchived()) {
      // client filter after fetch — easier: fetch all and filter, but we rely on API to exclude archived by not requesting it
      // For now, fetch and filter client-side if needed
    }
    this.http.get<any>(`${APP.apiBase}/applications`, {params}).subscribe({
      next: r => {
        let apps=r.applications||[];
        if(!this.tableStatus && !this.showArchived()) apps=apps.filter((a:any)=>a.status!=='archived');
        this.tableApps.set(apps);
        this.tableTotal.set(r.total || apps.length);
        this.tableLoading.set(false);
      },
      error: () => this.tableLoading.set(false),
    });
  }

  loadTimeline(appId: string) {
    this.timeline.set([]);
    this.timelineLoading.set(true);
    this.http.get<any[]>(`${APP.apiBase}/applications/${appId}/history`).subscribe({
      next: h => { this.timeline.set(h||[]); this.timelineLoading.set(false); },
      error: () => this.timelineLoading.set(false),
    });
  }

  loadTodayStats() {
    this.http.get<any>(`${APP.apiBase}/applications/today-stats`).subscribe({
      next: s => this.todayStats.set({
        applied_today: s?.applied_today || 0,
        naukri_applied_today: s?.naukri_applied_today || 0,
        linkedin_applied_today: s?.linkedin_applied_today || 0,
        discovered_today: s?.discovered_today || 0,
        day_start: s?.day_start || '',
        day_end: s?.day_end || '',
      }),
      error: () => {},
    });
  }

  refresh() {
    this.loading.set(true);
    this.loadTodayStats();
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
      next: () => { this.dragged.set(null); this.refresh(); this.loadTable(this.tablePage()); this.toast.success(`Moved to ${col} ✓`); },
      error: () => { this.dragged.set(null); this.toast.error('Move failed.'); },
    });
  }

  openDetail(a:any) { this.selected.set(a); this.loadTimeline(a.id); }
  closeDetail() { this.selected.set(null); this.timeline.set([]); }

  dismissSelected() {
    const s=this.selected(); if (!s?.job?.id) return;
    this.http.post(`${APP.apiBase}/jobs/${s.job.id}/dismiss`, {}).subscribe({
      next: () => { this.closeDetail(); this.refresh(); this.loadTable(this.tablePage()); this.toast.success('Dismissed ✓'); },
      error: () => this.toast.error('Could not dismiss.'),
    });
  }

  resolveWarning(a:any, hide:boolean) {
    if (hide) this.http.post(`${APP.apiBase}/jobs/${a.job?.id}/dismiss`, {}).subscribe({ next: ()=>{ this.refresh(); this.loadTable(this.tablePage()); this.toast.success('Hidden ✓'); }, error: ()=>this.toast.error('Could not hide.')});
    else this.http.patch(`${APP.apiBase}/applications/${a.id}`, { status: a.status, duplicate_warning:false }).subscribe({ next: ()=>{ this.refresh(); this.loadTable(this.tablePage()); this.toast.success('Kept ✓'); }, error: ()=>this.toast.error('Could not update.')});
  }
}
