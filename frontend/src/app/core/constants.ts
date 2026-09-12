/** Central frontend tunables — edit here instead of hunting through components. */
export const APP = {
  apiBase: '/api/v1',
  defaultThreshold: 70,
  dashboardPageSize: 10,
  jobsPageSize: 20,
  processesRefreshMs: 30000,
} as const;

export const KANBAN_ORDER = ['discovered', 'applied', 'interview', 'offered'] as const;

export const STATUS_TITLES: Record<string, string> = {
  discovered: 'Discovered',
  applied: 'Applied',
  interview: 'Interview',
  offered: 'Offered',
  rejected: 'Rejected',
  archived: 'Archived',
};
