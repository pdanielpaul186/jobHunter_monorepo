import { Component, signal, OnInit, inject, computed } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient, HttpErrorResponse } from '@angular/common/http';
import { RouterLink } from '@angular/router';
import { lastValueFrom } from 'rxjs';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

const BULK_DISMISS_CHUNK = 100;
const CONFIRM_PREVIEW_MAX = 40;

type DismissPreviewRow = { title: string; score: number | null };

type BulkDismissRes = {
  dismissed: number;
  dismissed_ids?: string[];
  skipped_engaged?: string[];
  skipped_missing_count?: number;
  skipped_already?: string[];
};

@Component({
  selector: 'app-review',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
  <div class="jh-page">
    <div class="flex flex-wrap gap-3 justify-between items-start mb-1">
      <div>
        <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Review</h1>
        <p class="text-sm mt-1 max-w-2xl" style="color:var(--jh-muted)">Below threshold — skim for false rejects. Same work, different title still matches on skills. Track anything worth pursuing.</p>
      </div>
      <div class="flex gap-2 flex-wrap items-center justify-end flex-1 min-w-[min(100%,20rem)] max-w-3xl">
        <input class="jh-input !w-56 min-w-[10rem] max-w-full" placeholder="Filter by title/company…" [(ngModel)]="filter" (ngModelChange)="applyFilter()" />
        <select class="jh-input !w-auto shrink-0" [(ngModel)]="sortDir" (ngModelChange)="applyFilter()"><option value="desc">Best first</option><option value="asc">Lowest first</option></select>
        <button type="button" class="jh-btn-ghost jh-review-tool-btn shrink-0" (click)="exportExcel()" title="Download below-threshold jobs as Excel">Export (.xlsx)</button>
        @if (filtered().length) {
          <button type="button" class="jh-btn-ghost jh-review-tool-btn shrink-0" [disabled]="actionsLocked()" (click)="selectAllFiltered()">Select all ({{ filtered().length }})</button>
          @if (selectedCount()) {
            <button type="button" class="jh-btn-ghost jh-review-tool-btn shrink-0" [disabled]="actionsLocked()" (click)="clearSelection()">Clear</button>
          }
          <button
            type="button"
            class="jh-btn-ghost jh-review-tool-btn shrink-0"
            [disabled]="!selectedCount() || actionsLocked()"
            (click)="confirmDismissSelected()"
          >
            Dismiss selected
          </button>
          <button
            type="button"
            class="jh-btn-small jh-btn-danger shrink-0"
            [disabled]="actionsLocked()"
            (click)="confirmDismissAllFiltered()"
          >
            Dismiss all
          </button>
        }
      </div>
    </div>
    <div class="flex flex-wrap items-center gap-2 mb-4 text-xs" style="color:var(--jh-muted)">
      <span>{{ filtered().length }} jobs</span>
      <span>·</span>
      <span>Threshold {{ threshold() }}%</span>
      <button type="button" class="jh-btn-ghost jh-review-link-btn !px-2 !py-0.5 !text-xs" [disabled]="bulkWorking()" (click)="load()">Refresh</button>
      @if (selectedCount()) {
        <span>·</span>
        <span>{{ selectedCount() }} selected</span>
      }
    </div>

    @if (loading()) {
      <div class="grid gap-3 md:grid-cols-3">
        @for (i of [1,2,3,4,5,6]; track i) { <div class="jh-card"><div class="jh-skeleton h-5 w-3/4"></div><div class="jh-skeleton h-4 mt-3"></div><div class="jh-skeleton h-7 mt-4 w-32"></div></div> }
      </div>
    } @else if (filtered().length) {
      <div class="grid gap-3 md:grid-cols-3">
        @for (j of paged(); track j.job.id) {
          <div class="jh-card flex flex-col" [class.ring-2]="isSelected(j.job.id)" style="--tw-ring-color: var(--jh-blue)">
            <div class="flex justify-between items-start gap-2">
              <label class="flex items-start gap-2 min-w-0 flex-1 cursor-pointer">
                <input
                  type="checkbox"
                  class="mt-1 shrink-0"
                  [checked]="isSelected(j.job.id)"
                  [disabled]="actionsLocked()"
                  (change)="toggleSelected(j.job.id, $event)"
                  [attr.aria-label]="'Select ' + j.job.title"
                />
                <a [routerLink]="['/jobs', j.job.id]" class="font-semibold leading-tight hover:underline line-clamp-2" style="color:var(--jh-ink)" (click)="$event.stopPropagation()">{{ j.job.title }}</a>
              </label>
              <span class="flex gap-1.5 items-center shrink-0">
                <span class="jh-score" [class.jh-score-high]="(j.score?.score||0) >= 70" [class.jh-score-mid]="(j.score?.score||0) >= 40 && (j.score?.score||0) < 70">{{ j.score?.score }}%</span>
                <button class="w-7 h-7 rounded-full border flex items-center justify-center text-xs hover:opacity-80" style="border-color:var(--jh-line); color:var(--jh-muted)" (click)="dismiss([j.job.id])" title="Dismiss — hide this job" [disabled]="actionsLocked()">✕</button>
              </span>
            </div>
            <div class="text-sm mt-2 flex items-center gap-1.5 flex-wrap" style="color:var(--jh-gray)">
              <span class="jh-source" [class.jh-source-linkedin]="j.job.source==='linkedin'" [class.jh-source-naukri]="j.job.source==='naukri'">{{ j.job.source }}</span>
              <span class="truncate">{{ j.job.company }} • {{ j.job.location }}</span>
            </div>
            @if (j.job.salary_min || j.job.salary_max) {
              <div class="text-xs mt-1" style="color:var(--jh-muted)">₹ {{ j.job.salary_min || '—' }} – {{ j.job.salary_max || '—' }} @if (j.job.job_type){· {{ j.job.job_type }}}</div>
            }
            <div class="flex gap-1.5 mt-2 flex-wrap">
              @for (s of (j.score?.matched_skills||[]).slice(0,4); track s) { <span class="jh-tag jh-tag-mini jh-tag-green">{{ s }}</span> }
              @for (s of (j.score?.missing_skills||[]).slice(0,2); track s) { <span class="jh-tag jh-tag-mini jh-tag-amber">{{ s }}</span> }
              @if (!(j.score?.matched_skills||[]).length && !(j.score?.missing_skills||[]).length) { <span class="text-xs" style="color:var(--jh-muted)">No skill data</span> }
            </div>
            <div class="mt-3 flex gap-2 items-center flex-wrap">
              <button class="jh-btn-small" (click)="track(j.job.id)" [disabled]="tracked()[j.job.id] || actionsLocked()">Track → Discovered</button>
              @if (j.job.job_url) { <a [href]="j.job.job_url" target="_blank" class="text-xs underline" style="color:var(--jh-muted)">Open posting →</a> }
              @if (tracked()[j.job.id]) { <span class="text-xs font-medium" style="color:var(--jh-green)">Tracked ✓</span> }
            </div>
          </div>
        }
      </div>
      @if (totalPages() > 1) {
        <div class="flex justify-center gap-2 mt-6">
          <button class="jh-btn-ghost !px-3 !py-1" [disabled]="page()===1" (click)="page.set(page()-1)">‹ Prev</button>
          <span class="text-sm px-3 py-1" style="color:var(--jh-muted)">{{ page() }} / {{ totalPages() }}</span>
          <button class="jh-btn-ghost !px-3 !py-1" [disabled]="page()===totalPages()" (click)="page.set(page()+1)">Next ›</button>
        </div>
      }
    } @else {
      <div class="jh-card text-center py-10 border-dashed">
        <div class="text-2xl mb-2">◎</div>
        <p class="font-semibold" style="color:var(--jh-ink)">Nothing below threshold</p>
        <p class="text-sm" style="color:var(--jh-muted)">Everything made the cut, or no jobs yet. Try lowering threshold in Settings.</p>
      </div>
    }

    @if (confirmOpen()) {
      <div class="fixed inset-0 z-50 flex items-center justify-center p-4" style="background: rgba(15, 23, 42, 0.45)" role="dialog" aria-modal="true" aria-labelledby="review-dismiss-title">
        <div class="jh-card max-w-lg w-full shadow-lg max-h-[min(90vh,32rem)] flex flex-col">
          <h2 id="review-dismiss-title" class="text-lg font-bold shrink-0" style="color:var(--jh-ink)">{{ confirmTitle() }}</h2>
          <p class="text-sm mt-2 shrink-0" style="color:var(--jh-muted)">{{ confirmBody() }}</p>
          @if (confirmPreview().length) {
            <p class="text-xs font-semibold mt-3 mb-1 shrink-0" style="color:var(--jh-ink)">Jobs to dismiss</p>
            <ul class="text-sm overflow-y-auto flex-1 min-h-0 border rounded-lg divide-y max-h-52" style="border-color:var(--jh-line)">
              @for (row of confirmPreview(); track $index) {
                <li class="flex items-start justify-between gap-3 px-3 py-2">
                  <span class="line-clamp-2 leading-snug" style="color:var(--jh-ink)">{{ row.title }}</span>
                  <span class="jh-score shrink-0 text-xs" [class.jh-score-high]="(row.score||0) >= 70" [class.jh-score-mid]="(row.score||0) >= 40 && (row.score||0) < 70">{{ row.score ?? '—' }}%</span>
                </li>
              }
            </ul>
            @if (confirmPreviewMore()) {
              <p class="text-xs mt-2 shrink-0" style="color:var(--jh-muted)">…and {{ confirmPreviewMore() }} more not shown.</p>
            }
          }
          <div class="flex flex-nowrap items-center justify-end gap-2 mt-5 shrink-0">
            <button type="button" class="jh-btn-ghost jh-review-tool-btn" (click)="closeConfirm()" [disabled]="bulkWorking()">Cancel</button>
            <button type="button" class="jh-btn-small jh-btn-danger whitespace-nowrap" (click)="runConfirmedDismiss()" [disabled]="bulkWorking()">
              @if (bulkWorking()) { Dismissing… } @else { Dismiss {{ confirmCount() }} job{{ confirmCount() === 1 ? '' : 's' }} }
            </button>
          </div>
        </div>
      </div>
    }
  </div>
  `,
})
export class ReviewComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  jobs = signal<any[]>([]);
  filtered = signal<any[]>([]);
  selected = signal<Set<string>>(new Set());
  tracked = signal<Record<string, boolean>>({});
  loading = signal(true);
  bulkWorking = signal(false);
  threshold = signal(70);
  filter = '';
  sortDir: 'asc' | 'desc' = 'desc';
  page = signal(1);
  pageSize = 12;

  confirmOpen = signal(false);
  confirmTitle = signal('');
  confirmBody = signal('');
  confirmCount = signal(0);
  confirmPreview = signal<DismissPreviewRow[]>([]);
  confirmPreviewMore = signal(0);
  private pendingDismissIds: string[] = [];

  selectedCount = computed(() => this.selected().size);
  /** Block secondary dismiss/selection actions while confirm modal is open or bulk API runs. */
  actionsLocked = computed(() => this.confirmOpen() || this.bulkWorking());

  ngOnInit() { this.load(); }

  load() {
    if (this.bulkWorking()) return;
    this.confirmOpen.set(false);
    this.pendingDismissIds = [];
    this.confirmPreview.set([]);
    this.confirmPreviewMore.set(0);
    this.loading.set(true);
    this.clearSelection();
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({ next: u => this.threshold.set(u.preferences?.score_threshold ?? 70) });
    void this.fetchAllReviewJobs()
      .then(rows => {
        const sorted = rows.sort((a: any, b: any) => (b.score?.score || 0) - (a.score?.score || 0));
        this.jobs.set(sorted);
        this.applyFilter();
        this.loading.set(false);
      })
      .catch(() => this.loading.set(false));
  }

  private async fetchAllReviewJobs(): Promise<any[]> {
    const pageSize = 100;
    let page = 1;
    let total = Infinity;
    const acc: any[] = [];
    while (acc.length < total) {
      const r = await lastValueFrom(
        this.http.get<any>(`${APP.apiBase}/jobs`, {
          params: { threshold_met: 'false', page_size: String(pageSize), page: String(page) },
        }),
      );
      total = r.total ?? acc.length;
      const batch = r.jobs || [];
      acc.push(...batch);
      if (!batch.length) break;
      page += 1;
    }
    return acc;
  }

  applyFilter() {
    let list = [...this.jobs()];
    const q = this.filter.trim().toLowerCase();
    if (q) list = list.filter(j => `${j.job.title} ${j.job.company} ${j.job.location}`.toLowerCase().includes(q));
    list.sort((a: any, b: any) => this.sortDir === 'desc' ? (b.score?.score || 0) - (a.score?.score || 0) : (a.score?.score || 0) - (b.score?.score || 0));
    this.filtered.set(list);
    this.page.set(1);
    const allowed = new Set(list.map((j: any) => j.job.id as string));
    this.selected.update(set => {
      const next = new Set<string>();
      for (const id of set) {
        if (allowed.has(id)) next.add(id);
      }
      return next;
    });
  }

  totalPages() { return Math.max(1, Math.ceil(this.filtered().length / this.pageSize)); }
  paged() { const p = this.page(), s = this.pageSize; return this.filtered().slice((p - 1) * s, p * s); }

  isSelected(jobId: string) { return this.selected().has(jobId); }

  toggleSelected(jobId: string, ev: Event) {
    if (this.actionsLocked()) return;
    const checked = (ev.target as HTMLInputElement).checked;
    this.selected.update(set => {
      const next = new Set(set);
      if (checked) next.add(jobId);
      else next.delete(jobId);
      return next;
    });
  }

  selectAllFiltered() {
    if (this.actionsLocked()) return;
    const ids = this.filtered().map((j: any) => j.job.id as string);
    this.selected.set(new Set(ids));
  }

  clearSelection() {
    if (this.actionsLocked()) return;
    this.selected.set(new Set());
  }

  confirmDismissSelected() {
    if (this.actionsLocked()) return;
    const ids = [...this.selected()];
    if (!ids.length) return;
    this.openConfirm(
      'Dismiss selected jobs?',
      `Hide ${ids.length} selected job${ids.length === 1 ? '' : 's'} from Review and other feeds. You can restore dismissed jobs from job detail if needed.`,
      ids,
    );
  }

  confirmDismissAllFiltered() {
    if (this.actionsLocked()) return;
    const ids = this.filtered().map((j: any) => j.job.id as string);
    if (!ids.length) return;
    const q = this.filter.trim();
    const filterNote = q ? ` matching “${q}”` : '';
    this.openConfirm(
      'Dismiss all jobs in Review?',
      `Hide all ${ids.length} below-threshold job${ids.length === 1 ? '' : 's'}${filterNote}. This cannot be undone from Review — use job search or exports if you need them later.`,
      ids,
    );
  }

  private openConfirm(title: string, body: string, ids: string[]) {
    if (this.confirmOpen() || this.bulkWorking()) return;
    const { rows, more } = this.buildDismissPreview(ids);
    this.confirmTitle.set(title);
    this.confirmBody.set(body);
    this.confirmCount.set(ids.length);
    this.confirmPreview.set(rows);
    this.confirmPreviewMore.set(more);
    this.pendingDismissIds = ids;
    this.confirmOpen.set(true);
  }

  private buildDismissPreview(ids: string[]): { rows: DismissPreviewRow[]; more: number } {
    const byId = new Map(this.filtered().map((j: any) => [j.job.id as string, j]));
    const ordered = ids
      .map(id => byId.get(id))
      .filter((j): j is NonNullable<typeof j> => !!j)
      .sort((a, b) => (b.score?.score || 0) - (a.score?.score || 0));
    const rows: DismissPreviewRow[] = ordered.map(j => ({
      title: j.job.title as string,
      score: j.score?.score ?? null,
    }));
    return {
      rows: rows.slice(0, CONFIRM_PREVIEW_MAX),
      more: Math.max(0, rows.length - CONFIRM_PREVIEW_MAX),
    };
  }

  closeConfirm() {
    if (this.bulkWorking()) return;
    this.confirmOpen.set(false);
    this.pendingDismissIds = [];
    this.confirmPreview.set([]);
    this.confirmPreviewMore.set(0);
  }

  runConfirmedDismiss() {
    const ids = [...this.pendingDismissIds];
    void this.dismiss(ids, true).then(ok => {
      if (ok) this.closeConfirm();
    });
  }

  exportExcel() {
    this.http.get(`${APP.apiBase}/jobs/export?scope=review`, { responseType: 'blob' }).subscribe({
      next: (blob: Blob) => {
        const name = `jobhunter_for_review_${new Date().toISOString().slice(0, 10)}.xlsx`;
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = name; a.click();
        URL.revokeObjectURL(url);
        this.toast.success('Export downloaded ✓');
      },
      error: () => this.toast.error('Export failed.'),
    });
  }

  private removeJobsFromUi(ids: Iterable<string>) {
    const remove = new Set(ids);
    if (!remove.size) return;
    this.jobs.update(l => l.filter(j => !remove.has(j.job.id)));
    this.selected.update(set => {
      const next = new Set(set);
      for (const id of remove) next.delete(id);
      return next;
    });
    this.applyFilter();
  }

  async dismiss(jobIds: string[], fromConfirm = false): Promise<boolean> {
    if (!jobIds.length || this.bulkWorking()) return false;
    if (this.confirmOpen() && !fromConfirm) return false;
    this.bulkWorking.set(true);
    const removedFromUi = new Set<string>();
    let totalDismissed = 0;
    let hadHardError = false;
    try {
      for (let i = 0; i < jobIds.length; i += BULK_DISMISS_CHUNK) {
        const chunk = jobIds.slice(i, i + BULK_DISMISS_CHUNK);
        let res: BulkDismissRes;
        try {
          res = await lastValueFrom(
            this.http.post<BulkDismissRes>(`${APP.apiBase}/jobs/bulk-dismiss`, { job_ids: chunk }),
          );
        } catch (err: unknown) {
          hadHardError = true;
          const status = err instanceof HttpErrorResponse ? err.status : 0;
          if (status === 429) {
            this.toast.error('Too many dismiss requests — wait a minute and try again.');
          } else if (status === 409) {
            this.toast.error('Dismiss conflict — refresh and retry.');
          } else {
            this.toast.error('Could not dismiss — try again for remaining jobs.');
          }
          break;
        }
        totalDismissed += res.dismissed ?? 0;
        for (const id of res.dismissed_ids ?? []) removedFromUi.add(id);
        for (const id of res.skipped_already ?? []) removedFromUi.add(id);
        if (res.skipped_engaged?.length) {
          this.toast.info(`${res.skipped_engaged.length} job(s) skipped — already engaged on your board.`);
        }
        if (res.skipped_missing_count) {
          this.toast.info(`${res.skipped_missing_count} job(s) were not found.`);
        }
      }
      this.removeJobsFromUi(removedFromUi);
      if (hadHardError) {
        if (totalDismissed > 0 || removedFromUi.size > 0) {
          const n = totalDismissed || removedFromUi.size;
          this.toast.success(
            `Updated ${n} job${n === 1 ? '' : 's'} ✓ — a later batch failed; refresh to dismiss the rest.`,
          );
          return true;
        }
        return false;
      }
      if (totalDismissed) {
        this.toast.success(`Dismissed ${totalDismissed} job${totalDismissed === 1 ? '' : 's'} ✓`);
        return true;
      }
      if (removedFromUi.size) {
        this.toast.info('No new dismissals — some jobs were already hidden.');
        return true;
      }
      this.toast.info('No jobs were dismissed.');
      return false;
    } finally {
      this.bulkWorking.set(false);
    }
  }

  track(jobId: string) {
    if (this.tracked()[jobId] || this.actionsLocked()) return;
    this.tracked.update(m => ({ ...m, [jobId]: true }));
    this.http.post(`${APP.apiBase}/applications`, { job_id: jobId }).subscribe({
      next: () => {
        this.jobs.update(l => l.filter(j => j.job.id !== jobId));
        this.selected.update(set => {
          const next = new Set(set);
          next.delete(jobId);
          return next;
        });
        this.applyFilter();
        this.toast.success('Tracked → Discovered ✓');
      },
      error: () => {
        this.tracked.update(m => { const c = { ...m }; delete c[jobId]; return c; });
        this.toast.error('Could not track.');
      },
    });
  }
}