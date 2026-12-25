/**
 * How long the server keeps what it does not keep for the life of the account, as
 * `docs/ARCHITECTURE.md` and `docs/API.md` say. The privacy page takes every number from here.
 */
export const RETENTION = {
  notificationDays: 14,
  otherWorkoutDays: 14,
  copyDays: 30,
  sessionDays: 30,
  signInMinutes: 15,
  lostAccessDays: 30,
} as const;
