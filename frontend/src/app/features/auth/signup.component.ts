import { Component, signal, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { HttpClient } from '@angular/common/http';
import { Router, RouterLink } from '@angular/router';
import { APP } from '../../core/constants';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-signup',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
  <div class="min-h-screen flex items-center justify-center p-4" style="background:var(--jh-bg)">
    <div class="jh-card w-full max-w-sm">
      <div class="text-center mb-6">
        <div class="w-10 h-10 rounded-xl mx-auto flex items-center justify-center text-white font-extrabold" style="background:var(--jh-blue)">JH</div>
        <h1 class="text-xl font-extrabold mt-3" style="color:var(--jh-ink)">Create account</h1>
        <p class="text-sm" style="color:var(--jh-muted)">First account becomes admin. Others need an invite code.</p>
      </div>
      <label class="block text-xs font-semibold mb-1" style="color:var(--jh-gray)">Name</label>
      <input class="jh-input" placeholder="Ada Lovelace" [(ngModel)]="name">
      <label class="block text-xs font-semibold mt-3 mb-1" style="color:var(--jh-gray)">Email</label>
      <input class="jh-input" type="email" placeholder="ada@example.com" [(ngModel)]="email">
      <label class="block text-xs font-semibold mt-3 mb-1" style="color:var(--jh-gray)">Password</label>
      <div class="relative">
        <input class="jh-input pr-10" [type]="show ? 'text' : 'password'" placeholder="Min 8 chars" [(ngModel)]="password">
        <button type="button" class="!absolute right-1 top-1 !px-2 !py-1 !bg-transparent !shadow-none !text-xs" style="color:var(--jh-muted)" (click)="show=!show">{{ show ? 'Hide' : 'Show' }}</button>
      </div>
      <label class="block text-xs font-semibold mt-3 mb-1" style="color:var(--jh-gray)">Invite code <span class="font-normal" style="color:var(--jh-muted)">(if required)</span></label>
      <input class="jh-input" placeholder="e.g. JOBS-2026" [(ngModel)]="inviteCode">
      <button class="w-full mt-4" (click)="signup()" [disabled]="busy()">{{ busy() ? 'Creating…' : 'Create account' }}</button>
      @if (error()) { <p class="text-sm mt-3 px-3 py-2 rounded-lg text-center" style="background:var(--jh-red-soft); color:var(--jh-red)">{{ error() }}</p> }
      <p class="mt-4 text-sm text-center" style="color:var(--jh-muted)">Have an account? <a routerLink="/login" class="font-semibold underline" style="color:var(--jh-blue)">Log in</a></p>
    </div>
  </div>
  `,
})
export class SignupComponent {
  private http=inject(HttpClient); private toast=inject(ToastService); private router=inject(Router);
  name=''; email=''; password=''; inviteCode=''; show=false;
  error=signal(''); busy=signal(false);
  signup() {
    if (!this.email || !this.password) { this.error.set('Email and password required.'); return; }
    if (this.password.length < 8) { this.error.set('Password must be at least 8 characters.'); return; }
    this.busy.set(true); this.error.set('');
    const body:any={name:this.name, email:this.email, password:this.password};
    if(this.inviteCode.trim()) body.invite_code=this.inviteCode.trim();
    this.http.post(`${APP.apiBase}/auth/register`, body).subscribe({
      next: ()=>{ this.busy.set(false); this.toast.success('Account created — please log in ✓'); this.router.navigate(['/login']); },
      error: err=>{ this.busy.set(false); this.error.set(err.error?.detail||'Signup failed — invite code required?'); },
    });
  }
}
