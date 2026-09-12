import { Routes } from '@angular/router';
import { authGuard } from './core/auth.guard';

export const routes: Routes = [
  { path: 'login', loadComponent: () => import('./features/auth/login.component').then(m => m.LoginComponent) },
  { path: 'signup', loadComponent: () => import('./features/auth/signup.component').then(m => m.SignupComponent) },
  {
    path: '',
    canActivate: [authGuard],
    children: [
      { path: '', redirectTo: 'dashboard', pathMatch: 'full' },
      { path: 'dashboard', loadComponent: () => import('./features/dashboard/dashboard.component').then(m => m.DashboardComponent) },
      { path: 'review', loadComponent: () => import('./features/review/review.component').then(m => m.ReviewComponent) },
      { path: 'jobs/:id', loadComponent: () => import('./features/job-detail/job-detail.component').then(m => m.JobDetailComponent) },
      { path: 'applications', loadComponent: () => import('./features/applications/applications.component').then(m => m.ApplicationsComponent) },
      { path: 'resume', loadComponent: () => import('./features/resume-builder/resume-builder.component').then(m => m.ResumeBuilderComponent) },
      { path: 'extraction/:taskId', loadComponent: () => import('./features/extraction/extraction.component').then(m => m.ExtractionComponent) },
      { path: 'prep/:jobId', loadComponent: () => import('./features/interview-prep/interview-prep.component').then(m => m.InterviewPrepComponent) },
      { path: 'processes', loadComponent: () => import('./features/processes/processes.component').then(m => m.ProcessesComponent) },
      { path: 'settings', loadComponent: () => import('./features/settings/settings.component').then(m => m.SettingsComponent) },
    ],
  },
  { path: '**', redirectTo: 'dashboard' },
];
