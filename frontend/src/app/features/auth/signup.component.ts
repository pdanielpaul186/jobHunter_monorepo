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
  <div class="jh-page"><div class="jh-card max-w-sm mx-auto">
    <h1 class="text-2xl font-bold mb-4">Create account</h1>
    <p class="text-sm text-gray-500 mb-4">First account becomes admin. Others need an invite code.</p>
    <input class="border p-2 w-full mb-2" placeholder="Name" [(ngModel)]="name">
    <input class="border p-2 w-full mb-2" placeholder="Email" [(ngModel)]="email">
    <input class="border p-2 w-full mb-2" type="password" placeholder="Password (min 8 chars)" [(ngModel)]="password">
    <input class="border p-2 w-full mb-4" placeholder="Invite code (if required)" [(ngModel)]="inviteCode">
    <button class="bg-blue-600 text-white px-4 py-2 rounded w-full" (click)="signup()" [disabled]="busy()">Sign up</button>
    @if (error()) { <p class="text-red-600 mt-2">{{ error() }}</p> }
    <p class="mt-4 text-sm">Have an account? <a routerLink="/login" class="text-blue-600 underline">Log in</a></p>
  </div></div>
  `,
})
export class SignupComponent {
  private http = inject(HttpClient);
  private toast = inject(ToastService);
  private router = inject(Router);
  name = ''; email = ''; password = ''; inviteCode = '';
  error = signal(''); busy = signal(false);

  signup() {
    this.busy.set(true); this.error.set('');
    const body: any = { name: this.name, email: this.email, password: this.password };
    if (this.inviteCode.trim()) body.invite_code = this.inviteCode.trim();
    this.http.post(`${APP.apiBase}/auth/register`, body).subscribe({
      next: () => { this.busy.set(false); this.toast.success('Account created — please log in ✓'); this.router.navigate(['/login']); },
      error: err => { this.busy.set(false); this.error.set(err.error?.detail || 'Signup failed — invite code required?'); },
    });
  }
}
