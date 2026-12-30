'use client';
import { createContext, useCallback, useContext } from 'react';
import type { Action, Me, Role } from './api';

export const MeContext = createContext<Me | null>(null);
/** Hides what a role cannot use. The server checks every request again, so this is only for a tidy screen. */
export function useCan() {
  const me = useContext(MeContext);
  return useCallback((a: Action) => me?.can.includes(a) ?? false, [me]);
}
export const ROLE: Record<Role, { name: string; does: string }> = {
  supervisor: { name: 'Supervisor', does: 'Decides cases, changes rules, manages the team' },
  analyst: { name: 'Analyst', does: 'Loads data, builds cases, adds notes and exports' },
  viewer: { name: 'Viewer', does: 'Looks at everything, changes nothing' },
};
export const ROLES: Role[] = ['supervisor', 'analyst', 'viewer'];
