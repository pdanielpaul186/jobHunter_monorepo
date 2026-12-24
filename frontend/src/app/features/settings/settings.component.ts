import { Component, signal, OnInit, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [CommonModule, FormsModule],
  template: `
  <div class="jh-page max-w-2xl">
    <h1 class="text-2xl font-extrabold tracking-tight" style="color:var(--jh-ink)">Settings</h1>
    <p class="text-sm mt-1 mb-4" style="color:var(--jh-muted)">Profile, preferences, and danger zone.</p>

    <div class="flex gap-2 mb-4 p-1 rounded-xl w-fit" style="background:var(--jh-line)">
      <button class="px-4 py-1.5 rounded-lg text-sm font-semibold transition-colors" [style.background]="activeTab()==='general' ? 'var(--jh-card)' : 'transparent'" [style.color]="activeTab()==='general' ? 'var(--jh-ink)' : 'var(--jh-gray)'" [style.boxShadow]="activeTab()==='general' ? 'var(--jh-shadow)' : 'none'" (click)="activeTab.set('general')">General</button>
      <button class="px-4 py-1.5 rounded-lg text-sm font-semibold transition-colors" [style.background]="activeTab()==='danger' ? '#fee2e2' : 'transparent'" [style.color]="activeTab()==='danger' ? '#dc2626' : 'var(--jh-gray)'" (click)="activeTab.set('danger')">Danger zone</button>
    </div>

    @if (activeTab()==='general') {
      <div class="jh-card mb-4">
        <h3 class="font-bold">Profile</h3>
        <label class="block text-xs font-semibold mt-3" style="color:var(--jh-gray)">Display name</label>
        <input class="jh-input mt-1" [(ngModel)]="name" placeholder="Your name">
        <label class="block text-xs font-semibold mt-3" style="color:var(--jh-gray)">Current title <span class="font-normal" style="color:var(--jh-muted)">(auto-filled from latest resume role)</span></label>
        <input class="jh-input mt-1" [(ngModel)]="currentTitle" placeholder="e.g. Senior Data Analyst">
        @if (titleSource()==='resume') { <p class="text-xs mt-1" style="color:var(--jh-muted)">Taken from your latest resume upload.</p> }
        @else if (titleSource()==='manual') { <p class="text-xs mt-1" style="color:var(--jh-green)">Manually set by you.</p> }
        @else { <p class="text-xs mt-1" style="color:var(--jh-amber)">No title yet — upload a resume or type one here.</p> }
        <div class="flex gap-2 mt-3 items-center">
          <button (click)="save()" [disabled]="saving()">{{ saving() ? 'Saving…' : 'Save profile' }}</button>
          @if (saved()) { <span class="text-sm font-medium" style="color:var(--jh-green)">Saved ✓</span> }
        </div>
      </div>

      <div class="jh-card">
        <h3 class="font-bold">Job preferences</h3>
        <label class="block text-xs font-semibold mt-3" style="color:var(--jh-gray)">Score threshold: {{ threshold }}%</label>
        <input type="range" min="0" max="100" [(ngModel)]="threshold" class="w-full mt-2 accent-indigo-600" />
        <div class="flex justify-between text-xs" style="color:var(--jh-muted)"><span>0 — show all</span><span>100 — strict</span></div>
        <p class="text-xs mt-1" style="color:var(--jh-muted)">Jobs below this go to Review. Above → discovered → action needed.</p>
        <label class="block text-xs font-semibold mt-3" style="color:var(--jh-gray)">Locations (comma-separated)</label>
        <input class="jh-input mt-1" [(ngModel)]="locationsStr" placeholder="Bangalore, Remote">
        <label class="flex items-center gap-2 mt-3 pt-3 border-t" style="border-color:var(--jh-line); color:var(--jh-gray)">
          <input type="checkbox" class="!w-auto" [(ngModel)]="showArchived" />
          <span class="text-sm font-semibold">Show archived column in Kanban</span>
          <span class="text-xs ml-auto" style="color:var(--jh-muted)">{{ showArchived ? 'Visible' : 'Hidden (default)' }}</span>
        </label>
        <p class="text-xs mt-1" style="color:var(--jh-muted)">Archive is hidden by default. Enable to view/restore archived jobs.</p>
        <button class="mt-3" (click)="savePrefs()">Save preferences</button>
      </div>

      <div class="jh-card mt-4">
        <h3 class="font-bold">Scrape schedule <span class="text-xs font-normal px-2 py-0.5 rounded-full" style="background:var(--jh-blue-soft); color:var(--jh-blue)">per-user cron</span></h3>
        <p class="text-xs mt-1" style="color:var(--jh-muted)">When the worker scrapes for you. External cron ticks every 15 min and runs only if you're due. Turn off to pause.</p>
        <label class="flex items-center gap-2 mt-3 text-sm font-semibold" style="color:var(--jh-gray)">
          <input type="checkbox" class="!w-auto" [checked]="scrapeEnabled()" (change)="scrapeEnabled.set($any($event.target).checked)" /> Enabled
        </label>
        <label class="block text-xs font-semibold mt-3" style="color:var(--jh-gray)">Timezone</label>
        <select class="jh-input mt-1" [(ngModel)]="scrapeTimezone">
          @for (z of timezones; track z) { <option [value]="z">{{ z }}</option> }
        </select>
        <button type="button" class="jh-btn-ghost mt-2 !text-xs" (click)="useBrowserTimezone()">Use my timezone</button>
        <label class="block text-xs font-semibold mt-3" style="color:var(--jh-gray)">Times in the timezone above (24h)</label>
        @for (t of scrapeTimes; track $index; let i = $index) {
          <div class="flex gap-2 mt-2 items-center">
            <input class="jh-input" type="time" [ngModel]="scrapeTimes[i]" (ngModelChange)="setTime(i, $event)">
            <button type="button" class="jh-btn-ghost !text-xs" (click)="removeTime(i)" [disabled]="scrapeTimes.length < 2">Remove</button>
          </div>
        }
        <button type="button" class="jh-btn-ghost mt-2 !text-xs" (click)="addTime()">Add time</button>
        <p class="text-xs mt-2" style="color:var(--jh-muted)">Saved as UTC so the schedule survives timezone changes: {{ utcPreview() }}</p>
        <div class="flex gap-2 mt-3">
          <button (click)="saveSchedule()" [disabled]="scheduleSaving()">{{ scheduleSaving() ? 'Saving…' : 'Save schedule' }}</button>
          @if (scheduleSaved()) { <span class="text-sm font-medium self-center" style="color:var(--jh-green)">Saved ✓ — next tick will honor it</span> }
        </div>
        @if (scheduleError()) { <p class="text-xs mt-2" style="color:var(--jh-red)">{{ scheduleError() }}</p> }
      </div>

      @if (isAdmin()) {
        <div class="jh-card mt-4" style="border-left:4px solid var(--jh-blue)">
          <h3 class="font-bold">Invite codes <span class="text-xs font-normal px-2 py-0.5 rounded-full" style="background:var(--jh-blue-soft); color:var(--jh-blue)">admin</span></h3>
          <p class="text-sm mt-1" style="color:var(--jh-muted)">Create codes to share with others. They paste it at signup.</p>
          <div class="flex flex-wrap gap-2 mt-3">
            <input class="jh-input !flex-1 !min-w-[12rem]" placeholder="Custom code (optional)" [(ngModel)]="newInviteCode">
            <input class="jh-input !w-24" type="number" min="1" max="100" [(ngModel)]="inviteMaxUses">
            <button (click)="createInvite()">Create</button>
          </div>
          @if (invites().length) {
            <div class="overflow-auto mt-3">
              <table class="jh-table">
                <thead><tr><th>Code</th><th>Uses</th><th>Expires</th><th></th></tr></thead>
                <tbody>
                  @for (inv of invites(); track inv.id) {
                    <tr><td class="font-mono font-semibold">{{ inv.code }}</td><td>{{ inv.uses }}/{{ inv.max_uses }}</td><td class="text-xs" style="color:var(--jh-muted)">{{ inv.expires_at ? (inv.expires_at | date:'shortDate') : '—' }}</td><td><button class="jh-btn-ghost !text-xs !px-2 !py-1" (click)="copyCode(inv.code)">Copy</button></td></tr>
                  }
                </tbody>
              </table>
            </div>
          } @else { <p class="text-sm mt-2" style="color:var(--jh-muted)">No codes yet.</p> }
        </div>
      }
    }

    @if (activeTab()==='danger') {
      <div class="jh-card" style="border:2px solid #fecaca">
        <h3 class="font-bold" style="color:#dc2626">Danger zone</h3>
        <p class="text-sm mt-1" style="color:var(--jh-muted)">Irreversible deletions. Your account stays — only selected data is wiped.</p>

        <div class="border rounded-xl p-4 mt-4" style="border-color:var(--jh-line)">
          <h4 class="font-semibold text-sm">Delete all jobs</h4>
          <p class="text-xs mt-1" style="color:var(--jh-muted)">Removes every job, score, application, and scraper run. Keeps resume/skills.</p>
          @if (dangerConfirm()!=='jobs') {
            <button class="jh-btn-danger mt-3" (click)="dangerConfirm.set('jobs'); dangerInput=''">Delete all jobs</button>
          } @else {
            <p class="text-sm font-semibold mt-3">Type <span class="font-mono px-1 rounded" style="background:var(--jh-line)">DELETE</span> to confirm:</p>
            <div class="flex gap-2 mt-2"><input class="jh-input" placeholder="DELETE" [(ngModel)]="dangerInput"><button class="jh-btn-danger" [disabled]="dangerInput!=='DELETE'" (click)="deleteJobs()">Confirm</button><button class="jh-btn-ghost" (click)="dangerConfirm.set(null)">Cancel</button></div>
          }
        </div>

        <div class="border rounded-xl p-4 mt-3" style="border-color:var(--jh-line)">
          <h4 class="font-semibold text-sm">Delete resume and jobs</h4>
          <p class="text-xs mt-1" style="color:var(--jh-muted)">Removes jobs plus resume text, skills, and history. Keeps name/email/threshold.</p>
          @if (dangerConfirm()!=='jobsAndResume') {
            <button class="jh-btn-danger mt-3" (click)="dangerConfirm.set('jobsAndResume'); dangerInput=''">Delete resume and jobs</button>
          } @else {
            <p class="text-sm font-semibold mt-3">Type <span class="font-mono px-1 rounded" style="background:var(--jh-line)">DELETE</span> to confirm:</p>
            <div class="flex gap-2 mt-2"><input class="jh-input" placeholder="DELETE" [(ngModel)]="dangerInput"><button class="jh-btn-danger" [disabled]="dangerInput!=='DELETE'" (click)="deleteJobsAndResume()">Confirm</button><button class="jh-btn-ghost" (click)="dangerConfirm.set(null)">Cancel</button></div>
          }
        </div>
      </div>
    }
  </div>
  `,
})
export class SettingsComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  name=''; currentTitle=''; titleSource=signal<'resume'|'manual'|'none'>('none');
  threshold=70; locationsStr=''; showArchived=false; saving=signal(false); saved=signal(false);
  isAdmin=signal(false); invites=signal<any[]>([]); newInviteCode=''; inviteMaxUses=1;
  activeTab=signal<'general'|'danger'>('general');
  dangerConfirm=signal<null|'jobs'|'jobsAndResume'>(null); dangerInput='';
  private initialTitle=''; private hasResume=false;
  scrapeEnabled=signal(true); scrapeTimes: string[] = ['08:00', '20:00']; scrapeTimezone='Asia/Kolkata';
  scrapeTimesUtc: string[] = [];
  timezones = ['Asia/Kolkata','Asia/Dubai','UTC','Europe/London','Europe/Berlin','America/New_York','America/Chicago','America/Los_Angeles','Australia/Sydney','Asia/Singapore','Asia/Tokyo'];
  scheduleSaving=signal(false); scheduleSaved=signal(false); scheduleError=signal('');

  ngOnInit() {
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({ next: u=>{
      this.name=u.name||'';
      this.currentTitle=u.preferences?.current_title||'';
      this.initialTitle=this.currentTitle;
      this.threshold=u.preferences?.score_threshold??70;
      this.locationsStr=(u.preferences?.locations||[]).join(', ');
      this.showArchived=!!u.preferences?.show_archived;
      this.hasResume=!!(u.resume_text || (u.skills||[]).length);
      this.titleSource.set(!this.currentTitle ? 'none' : (this.hasResume && this.currentTitle===this.initialTitle ? 'resume' : 'manual'));
      this.isAdmin.set(!!u.is_admin);
      if(u.is_admin) this.loadInvites();
    }});
    this.http.get<any>(`${APP.apiBase}/users/me/scrape-schedule`).subscribe({
      next: s=>{ this.scrapeEnabled.set(s.enabled ?? true); this.scrapeTimes=[...(s.times||['08:00','20:00'])]; this.scrapeTimezone=s.timezone||'Asia/Kolkata'; this.scrapeTimesUtc=[...(s.times_utc||[])]; if(!this.timezones.includes(this.scrapeTimezone)) this.timezones=[this.scrapeTimezone, ...this.timezones]; },
      error: ()=>{},
    });
  }

  loadInvites() { this.http.get<any[]>(`${APP.apiBase}/auth/invites`).subscribe({ next: l=>this.invites.set(l||[]) }); }
  createInvite() {
    const body:any={max_uses:this.inviteMaxUses||1}; if(this.newInviteCode.trim()) body.code=this.newInviteCode.trim();
    this.http.post<any>(`${APP.apiBase}/auth/invite`, body).subscribe({
      next: code=>{ this.toast.success(`Invite ${code.code} created ✓`); this.newInviteCode=''; this.loadInvites(); },
      error: err=>this.toast.error(err.error?.detail||'Could not create invite'),
    });
  }
  copyCode(c:string) { navigator.clipboard.writeText(c); this.toast.success(`Copied ${c} ✓`); }
  deleteJobs() { this.http.delete(`${APP.apiBase}/users/admin/jobs`).subscribe({ next: ()=>{ this.toast.success('All jobs deleted ✓'); this.dangerConfirm.set(null); this.dangerInput=''; }, error: err=>this.toast.error(err.error?.detail||'Delete failed')}); }
  deleteJobsAndResume() { this.http.delete(`${APP.apiBase}/users/admin/jobs-and-resume`).subscribe({ next: ()=>{ this.toast.success('Jobs and resume deleted ✓'); this.dangerConfirm.set(null); this.dangerInput=''; }, error: err=>this.toast.error(err.error?.detail||'Delete failed')}); }

  save() {
    this.saving.set(true); this.saved.set(false);
    this.http.put(`${APP.apiBase}/users/me`, { name:this.name }).subscribe({
      next: ()=>{
        this.http.put(`${APP.apiBase}/users/me/preferences`, { current_title:this.currentTitle||null }).subscribe({
          next: ()=>{ this.saving.set(false); this.saved.set(true); this.initialTitle=this.currentTitle; this.titleSource.set(this.currentTitle ? 'manual' : 'none'); this.toast.success('Profile saved ✓'); },
          error: ()=>{ this.saving.set(false); this.toast.error('Could not save profile.'); },
        });
      },
      error: ()=>this.saving.set(false),
    });
  }

  savePrefs() {
    this.http.put(`${APP.apiBase}/users/me/preferences`, { score_threshold:this.threshold, locations:this.locationsStr.split(',').map(s=>s.trim()).filter(Boolean), current_title:this.currentTitle||null, show_archived: this.showArchived }).subscribe({
      next: ()=>this.toast.success('Preferences saved ✓'),
      error: ()=>this.toast.error('Could not save preferences.'),
    });
  }

  setTime(i: number, value: string) { this.scrapeTimes[i] = value; }
  addTime() { this.scrapeTimes = [...this.scrapeTimes, '09:00']; }
  removeTime(i: number) { this.scrapeTimes = this.scrapeTimes.filter((_, idx) => idx !== i); }
  useBrowserTimezone() {
    const z = Intl.DateTimeFormat().resolvedOptions().timeZone;
    if (z && !this.timezones.includes(z)) this.timezones = [z, ...this.timezones];
    this.scrapeTimezone = z || this.scrapeTimezone;
  }
  utcPreview(): string {
    if (this.scrapeTimesUtc.length) return this.scrapeTimesUtc.join(', ') + ' UTC';
    return 'computed on save';
  }

  saveSchedule() {
    this.scheduleSaving.set(true); this.scheduleSaved.set(false); this.scheduleError.set('');
    const times = this.scrapeTimes.map(s => (s || '').trim()).filter(Boolean);
    this.http.put<any>(`${APP.apiBase}/users/me/scrape-schedule`, { enabled: this.scrapeEnabled(), times, timezone: this.scrapeTimezone }).subscribe({
      next: s=>{ this.scheduleSaving.set(false); this.scheduleSaved.set(true); this.scrapeTimes=[...(s.times||times)]; this.scrapeTimesUtc=[...(s.times_utc||[])]; this.toast.success('Scrape schedule saved ✓'); },
      error: err=>{ this.scheduleSaving.set(false); this.scheduleError.set(err.error?.detail || 'Could not save schedule'); this.toast.error('Could not save schedule'); },
    });
  }
}
