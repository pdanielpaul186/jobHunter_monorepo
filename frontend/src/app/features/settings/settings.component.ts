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
    <h1 class="text-2xl font-bold mb-4">Settings</h1>
    <div class="flex gap-2 mb-4">
      <button [class.bg-blue-600]="activeTab()==='general'" [class.text-white]="activeTab()==='general'" class="border px-4 py-2 rounded" (click)="activeTab.set('general')">General</button>
      <button [class.bg-red-600]="activeTab()==='danger'" [class.text-white]="activeTab()==='danger'" class="border px-4 py-2 rounded" (click)="activeTab.set('danger')">Danger zone</button>
    </div>

    @if (activeTab()==='general') {
    <div class="border rounded p-3 mb-4">
      <h3 class="font-semibold mb-2">Profile</h3>
      <label class="block text-sm mb-1">Display name</label>
      <input class="jh-input" [(ngModel)]="name" placeholder="Your name">
      <label class="block text-sm mb-1">Current title <span class="text-gray-500">(auto-filled from latest resume role — correct here if wrong)</span></label>
      <input class="jh-input" [(ngModel)]="currentTitle" placeholder="e.g. Senior Data Analyst">
      @if (titleSource() === 'resume') { <p class="text-xs text-gray-500 mb-3">Taken from your latest resume upload.</p> }
      @else if (titleSource() === 'manual') { <p class="text-xs text-gray-500 mb-3">Manually set by you.</p> }
      @else { <p class="text-xs text-amber-600 mb-3">No title yet — upload a resume or type one here.</p> }
      <button class="bg-blue-600 text-white px-4 py-2 rounded" (click)="save()" [disabled]="saving()">{{ saving() ? 'Saving…' : 'Save' }}</button>
      @if (saved()) { <span class="text-green-600 text-sm ml-2">Saved ✓</span> }
    </div>

    <div class="border rounded p-3">
      <h3 class="font-semibold mb-2">Job preferences</h3>
      <label class="block text-sm mb-1">Score threshold (0–100)</label>
      <input class="jh-input" type="number" min="0" max="100" [(ngModel)]="threshold">
      <label class="block text-sm mb-1">Locations (comma-separated)</label>
      <input class="jh-input" [(ngModel)]="locationsStr" placeholder="Bangalore, Remote">
      <button class="bg-blue-600 text-white px-4 py-2 rounded" (click)="savePrefs()">Save preferences</button>
    </div>

    @if (isAdmin()) {
      <div class="border rounded p-3 mt-4" style="border-left:4px solid var(--jh-blue)">
        <h3 class="font-semibold mb-2">Invite codes (admin)</h3>
        <p class="text-sm text-gray-500 mb-2">Create codes to share with the other 5–6 users. They paste it at signup.</p>
        <div class="flex gap-2 mb-3">
          <input class="jh-input" style="flex:1" placeholder="Custom code (optional, auto if blank)" [(ngModel)]="newInviteCode">
          <input class="jh-input" style="width:6rem" type="number" min="1" max="100" [(ngModel)]="inviteMaxUses">
          <button class="bg-blue-600 text-white px-4 py-2 rounded" (click)="createInvite()">Create</button>
        </div>
        @if (invites().length) {
          <table class="jh-table">
            <thead><tr><th>Code</th><th>Uses</th><th>Expires</th><th></th></tr></thead>
            <tbody>
              @for (inv of invites(); track inv.id) {
                <tr><td class="font-mono font-semibold">{{ inv.code }}</td><td>{{ inv.uses }}/{{ inv.max_uses }}</td><td class="text-sm text-gray-500">{{ inv.expires_at ? (inv.expires_at | date:'shortDate') : '—' }}</td><td><button class="jh-btn-small" (click)="copyCode(inv.code)">Copy</button></td></tr>
              }
            </tbody>
          </table>
        } @else { <p class="text-sm text-gray-500">No codes yet.</p> }
      </div>
    }
    }

    @if (activeTab()==='danger') {
      <div class="border rounded p-3 mb-4" style="border:2px solid #dc2626">
        <h3 class="font-semibold mb-2" style="color:#dc2626">Danger zone</h3>
        <p class="text-sm text-gray-600 mb-4">Irreversible deletions. Your account stays — only selected data is wiped.</p>

        <div class="border rounded p-3 mb-3">
          <h4 class="font-semibold">Delete all jobs</h4>
          <p class="text-sm text-gray-500 mb-2">Removes every job, score, application, and scraper run. Keeps your resume, skills, and preferences.</p>
          @if (dangerConfirm()!=='jobs') {
            <button class="bg-red-600 text-white px-4 py-2 rounded" (click)="dangerConfirm.set('jobs'); dangerInput=''">Delete all jobs</button>
          } @else {
            <p class="text-sm font-semibold mb-2">Type <span class="font-mono">DELETE</span> to confirm:</p>
            <div class="flex gap-2">
              <input class="jh-input" placeholder="DELETE" [(ngModel)]="dangerInput">
              <button class="bg-red-600 text-white px-4 py-2 rounded" [disabled]="dangerInput!=='DELETE'" (click)="deleteJobs()">Confirm</button>
              <button class="border px-4 py-2 rounded" (click)="dangerConfirm.set(null)">Cancel</button>
            </div>
          }
        </div>

        <div class="border rounded p-3">
          <h4 class="font-semibold">Delete resume and jobs</h4>
          <p class="text-sm text-gray-500 mb-2">Removes all jobs plus your resume text, skills, and resume history. Resets experience/education/projects stored with the resume. Keeps name, email, threshold, and locations.</p>
          @if (dangerConfirm()!=='jobsAndResume') {
            <button class="bg-red-600 text-white px-4 py-2 rounded" (click)="dangerConfirm.set('jobsAndResume'); dangerInput=''">Delete resume and jobs</button>
          } @else {
            <p class="text-sm font-semibold mb-2">Type <span class="font-mono">DELETE</span> to confirm:</p>
            <div class="flex gap-2">
              <input class="jh-input" placeholder="DELETE" [(ngModel)]="dangerInput">
              <button class="bg-red-600 text-white px-4 py-2 rounded" [disabled]="dangerInput!=='DELETE'" (click)="deleteJobsAndResume()">Confirm</button>
              <button class="border px-4 py-2 rounded" (click)="dangerConfirm.set(null)">Cancel</button>
            </div>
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
  name = ''; currentTitle = ''; titleSource = signal<'resume' | 'manual' | 'none'>('none');
  threshold = 70; locationsStr = ''; saving = signal(false); saved = signal(false);
  isAdmin = signal(false);
  invites = signal<any[]>([]);
  newInviteCode = ''; inviteMaxUses = 1;
  activeTab = signal<'general' | 'danger'>('general');
  dangerConfirm = signal<null | 'jobs' | 'jobsAndResume'>(null);
  dangerInput = '';

  ngOnInit() {
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({ next: u => {
      this.name = u.name || '';
      this.currentTitle = u.preferences?.current_title || '';
      this.threshold = u.preferences?.score_threshold ?? 70;
      this.locationsStr = (u.preferences?.locations || []).join(', ');
      this.titleSource.set(this.currentTitle ? 'resume' : 'none');
      this.isAdmin.set(!!u.is_admin);
      if (u.is_admin) this.loadInvites();
    }});
  }

  loadInvites() {
    this.http.get<any[]>(`${APP.apiBase}/auth/invites`).subscribe({ next: list => this.invites.set(list || []), error: () => {} });
  }
  createInvite() {
    const body: any = { max_uses: this.inviteMaxUses || 1 };
    if (this.newInviteCode.trim()) body.code = this.newInviteCode.trim();
    this.http.post<any>(`${APP.apiBase}/auth/invite`, body).subscribe({
      next: code => { this.toast.success(`Invite ${code.code} created ✓`); this.newInviteCode = ''; this.loadInvites(); },
      error: err => this.toast.error(err.error?.detail || 'Could not create invite'),
    });
  }
  copyCode(code: string) {
    navigator.clipboard.writeText(code);
    this.toast.success(`Copied ${code} ✓`);
  }

  deleteJobs() {
    this.http.delete(`${APP.apiBase}/users/admin/jobs`).subscribe({
      next: () => { this.toast.success('All jobs deleted ✓'); this.dangerConfirm.set(null); this.dangerInput=''; },
      error: err => this.toast.error(err.error?.detail || 'Delete failed'),
    });
  }
  deleteJobsAndResume() {
    this.http.delete(`${APP.apiBase}/users/admin/jobs-and-resume`).subscribe({
      next: () => { this.toast.success('Jobs and resume deleted ✓'); this.dangerConfirm.set(null); this.dangerInput=''; },
      error: err => this.toast.error(err.error?.detail || 'Delete failed'),
    });
  }

  save() {
    this.saving.set(true); this.saved.set(false);
    this.http.put(`${APP.apiBase}/users/me`, { name: this.name }).subscribe({
      next: () => {
        this.http.put(`${APP.apiBase}/users/me/preferences`, { current_title: this.currentTitle || null }).subscribe({
          next: () => { this.saving.set(false); this.saved.set(true); this.titleSource.set(this.currentTitle ? 'manual' : 'none'); this.toast.success('Profile saved ✓'); },
          error: () => { this.saving.set(false); this.toast.error('Could not save profile.'); },
        });
      },
      error: () => this.saving.set(false),
    });
  }

  savePrefs() {
    this.http.put(`${APP.apiBase}/users/me/preferences`, {
      score_threshold: this.threshold,
      locations: this.locationsStr.split(',').map(s => s.trim()).filter(Boolean),
      current_title: this.currentTitle || null,
    }).subscribe({
      next: () => this.toast.success('Preferences saved ✓'),
      error: () => this.toast.error('Could not save preferences.'),
    });
  }
}
