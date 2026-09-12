import { Injectable, signal } from '@angular/core';
import { HttpClient } from '@angular/common/http';
import { tap } from 'rxjs';
import { APP } from './constants';

@Injectable({ providedIn: 'root' })
export class AuthService {
  accessToken = signal<string | null>(localStorage.getItem('access_token'));
  private api = `${APP.apiBase}`;

  constructor(private http: HttpClient) {}

  login(email: string, password: string) {
    return this.http.post<{ access_token: string; refresh_token: string }>(`${this.api}/auth/login`, { email, password }).pipe(
      tap(res => {
        this.accessToken.set(res.access_token);
        localStorage.setItem('access_token', res.access_token);
        localStorage.setItem('refresh_token', res.refresh_token);
      })
    );
  }

  logout() {
    this.accessToken.set(null);
    localStorage.removeItem('access_token');
    localStorage.removeItem('refresh_token');
  }

  isLoggedIn() {
    return !!this.accessToken();
  }
}
