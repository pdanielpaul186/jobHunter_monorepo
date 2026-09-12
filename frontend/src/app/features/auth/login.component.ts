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
  <div class="jh-page"><div class="jh-card max-w-sm mx-auto">
    <h1 class="text-2xl font-bold mb-4">Job Hunter Login</h1>
    <input class="border p-2 w-full mb-2" placeholder="Email" [(ngModel)]="email">
    <input class="border p-2 w-full mb-4" type="password" placeholder="Password" [(ngModel)]="password">
    <button class="bg-blue-600 text-white px-4 py-2 rounded w-full" (click)="login()">Login</button>
    @if (error) { <p class="text-red-600 mt-2">{{ error }}</p> }
    <p class="mt-4 text-sm">No account? <a routerLink="/signup" class="text-blue-600 underline">Sign up</a></p>
  </div></div>
  `,
})
export class LoginComponent {
  email = ''; password = ''; error = '';
  constructor(private auth: AuthService, private router: Router, private toast: ToastService) {}
  login() { this.auth.login(this.email, this.password).subscribe({ next: () => { this.toast.success('Logged in ✓'); this.router.navigate(['/dashboard']); }, error: () => { this.error = 'Invalid credentials'; this.toast.error('Login failed.'); } }); }
}
