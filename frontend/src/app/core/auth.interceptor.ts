import { HttpInterceptorFn, HttpClient, HttpErrorResponse } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, switchMap, throwError } from 'rxjs';
import { AuthService } from './auth.service';
import { APP } from './constants';

export const authInterceptor: HttpInterceptorFn = (req, next) => {
  const auth = inject(AuthService);
  const http = inject(HttpClient);
  const router = inject(Router);

  const token = auth.accessToken();
  if (token && req.url.startsWith(APP.apiBase)) {
    req = req.clone({ setHeaders: { Authorization: `Bearer ${token}` } });
  }

  return next(req).pipe(
    catchError((err: HttpErrorResponse) => {
      // Access token expired (15 min) → try refresh once, then retry
      if (err.status === 401 && req.url.startsWith(APP.apiBase) && !req.headers.has('X-Retry')) {
        const refresh = localStorage.getItem('refresh_token');
        if (!refresh) {
          auth.logout();
          router.navigate(['/login']);
          return throwError(() => err);
        }
        return http.post<{ access_token: string; refresh_token: string }>(
          `${APP.apiBase}/auth/refresh`, { refresh_token: refresh }
        ).pipe(
          switchMap(res => {
            auth.accessToken.set(res.access_token);
            localStorage.setItem('access_token', res.access_token);
            localStorage.setItem('refresh_token', res.refresh_token);
            const retry = req.clone({
              setHeaders: { Authorization: `Bearer ${res.access_token}`, 'X-Retry': '1' },
            });
            return next(retry);
          }),
          catchError(() => {
            auth.logout();
            router.navigate(['/login']);
            return throwError(() => err);
          })
        );
      }
      return throwError(() => err);
    })
  );
};
