import { Component } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { Router, RouterLink } from '@angular/router';
import { AuthService } from '../../core/auth.service';
import { ToastService } from '../../core/toast.service';

@Component({
  selector: 'app-login',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  template: `
  <div class="min-h-screen flex items-center justify-center p-4" style="background:var(--jh-bg)">
    <div class="jh-card w-full max-w-sm">
      <div class="text-center mb-6">
        <div class="w-10 h-10 rounded-xl mx-auto flex items-center justify-center text-white font-extrabold" style="background:var(--jh-blue)">JH</div>
        <h1 class="text-xl font-extrabold mt-3" style="color:var(--jh-ink)">Welcome back</h1>
        <p class="text-sm" style="color:var(--jh-muted)">Sign in to Job Hunter</p>
      </div>
      <label class="block text-xs font-semibold mb-1" style="color:var(--jh-gray)">Email</label>
      <input class="jh-input" type="email" placeholder="you@example.com" [(ngModel)]="email" (keyup.enter)="login()">
      <label class="block text-xs font-semibold mt-3 mb-1" style="color:var(--jh-gray)">Password</label>
      <div class="relative">
        <input class="jh-input pr-10" [type]="show ? 'text' : 'password'" placeholder="••••••••" [(ngModel)]="password" (keyup.enter)="login()">
        <button type="button" class="!absolute right-1 top-1 !px-2 !py-1 !bg-transparent !shadow-none !text-xs" style="color:var(--jh-muted)" (click)="show=!show">{{ show ? 'Hide' : 'Show' }}</button>
      </div>
      <button class="w-full mt-4" (click)="login()" [disabled]="busy">{{ busy ? 'Signing in…' : 'Sign in' }}</button>
      @if (error) { <p class="text-sm mt-3 px-3 py-2 rounded-lg text-center" style="background:var(--jh-red-soft); color:var(--jh-red)">{{ error }}</p> }
      <p class="mt-4 text-sm text-center" style="color:var(--jh-muted)">No account? <a routerLink="/signup" class="font-semibold underline" style="color:var(--jh-blue)">Sign up</a></p>
    </div>
  </div>
  `,
})
export class LoginComponent {
  email=''; password=''; error=''; show=false; busy=false;
  constructor(private auth: AuthService, private router: Router, private toast: ToastService) {}
  login() {
    if (!this.email || !this.password) { this.error='Email and password required.'; return; }
    this.busy=true; this.error='';
    this.auth.login(this.email, this.password).subscribe({
      next: ()=>{ this.toast.success('Logged in ✓'); this.router.navigate(['/dashboard']); },
      error: ()=>{ this.busy=false; this.error='Invalid credentials'; this.toast.error('Login failed.'); },
    });
  }
}
