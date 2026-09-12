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

    <div class="border rounded p-3 mb-4">
      <h3 class="font-semibold mb-2">Profile</h3>
      <label class="block text-sm mb-1">Display name</label>
      <input class="border p-2 w-full mb-3" [(ngModel)]="name" placeholder="Your name">
      <label class="block text-sm mb-1">Current title <span class="text-gray-500">(auto-filled from latest resume role — correct here if wrong)</span></label>
      <input class="border p-2 w-full mb-1" [(ngModel)]="currentTitle" placeholder="e.g. Senior Data Analyst">
      @if (titleSource() === 'resume') { <p class="text-xs text-gray-500 mb-3">Taken from your latest resume upload.</p> }
      @else if (titleSource() === 'manual') { <p class="text-xs text-gray-500 mb-3">Manually set by you.</p> }
      @else { <p class="text-xs text-amber-600 mb-3">No title yet — upload a resume or type one here.</p> }
      <button class="bg-blue-600 text-white px-4 py-2 rounded" (click)="save()" [disabled]="saving()">{{ saving() ? 'Saving…' : 'Save' }}</button>
      @if (saved()) { <span class="text-green-600 text-sm ml-2">Saved ✓</span> }
    </div>

    <div class="border rounded p-3">
      <h3 class="font-semibold mb-2">Job preferences</h3>
      <label class="block text-sm mb-1">Score threshold (0–100)</label>
      <input class="border p-2 w-full mb-3" type="number" min="0" max="100" [(ngModel)]="threshold">
      <label class="block text-sm mb-1">Locations (comma-separated)</label>
      <input class="border p-2 w-full mb-3" [(ngModel)]="locationsStr" placeholder="Bangalore, Remote">
      <button class="bg-blue-600 text-white px-4 py-2 rounded" (click)="savePrefs()">Save preferences</button>
    </div>
  </div>
  `,
})
export class SettingsComponent implements OnInit {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  name = ''; currentTitle = ''; titleSource = signal<'resume' | 'manual' | 'none'>('none');
  threshold = 70; locationsStr = ''; saving = signal(false); saved = signal(false);

  ngOnInit() {
    this.http.get<any>(`${APP.apiBase}/users/me`).subscribe({ next: u => {
      this.name = u.name || '';
      this.currentTitle = u.preferences?.current_title || '';
      this.threshold = u.preferences?.score_threshold ?? 70;
      this.locationsStr = (u.preferences?.locations || []).join(', ');
      this.titleSource.set(this.currentTitle ? 'resume' : 'none');
    }});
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
