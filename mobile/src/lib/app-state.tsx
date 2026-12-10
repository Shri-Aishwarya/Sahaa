/**
 * App-wide state: the user's profile (from the backend, the source of truth)
 * and the count of memories waiting for review.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { api, ApiError, type ProfileUpdate, type UserProfile } from '@/lib/api';

type LoadState = 'loading' | 'ready' | 'needs_onboarding' | 'error';

interface AppState {
  state: LoadState;
  error: ApiError | null;
  profile: UserProfile | null;
  fontScale: number;
  pendingCount: number;
  reload: () => Promise<void>;
  setProfile: (profile: UserProfile) => void;
  updateProfile: (update: ProfileUpdate) => Promise<UserProfile>;
  refreshPendingCount: () => Promise<void>;
}

const AppStateContext = createContext<AppState | null>(null);

export function AppStateProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState<LoadState>('loading');
  const [error, setError] = useState<ApiError | null>(null);
  const [profile, setProfileState] = useState<UserProfile | null>(null);
  const [pendingCount, setPendingCount] = useState(0);

  const refreshPendingCount = useCallback(async () => {
    try {
      const result = await api.listMemories('pending_approval');
      setPendingCount(result.total);
    } catch {
      // The badge is informational; the Memories screen shows real errors.
    }
  }, []);

  const setProfile = useCallback(
    (next: UserProfile) => {
      setProfileState(next);
      setState(next.onboarding_completed ? 'ready' : 'needs_onboarding');
    },
    [],
  );

  const reload = useCallback(async () => {
    setState('loading');
    setError(null);
    try {
      const me = await api.getMe();
      setProfile(me);
      await refreshPendingCount();
    } catch (err) {
      const apiError = err instanceof ApiError ? err : new ApiError(0, 'UNKNOWN', String(err));
      if (apiError.status === 404) {
        setProfileState(null);
        setState('needs_onboarding');
      } else {
        setError(apiError);
        setState('error');
      }
    }
  }, [refreshPendingCount, setProfile]);

  const updateProfile = useCallback(
    async (update: ProfileUpdate) => {
      const next = await api.updateMe(update);
      setProfile(next);
      return next;
    },
    [setProfile],
  );

  useEffect(() => {
    reload();
  }, [reload]);

  const value = useMemo<AppState>(
    () => ({
      state,
      error,
      profile,
      fontScale: profile?.accessibility.font_scale ?? 1,
      pendingCount,
      reload,
      setProfile,
      updateProfile,
      refreshPendingCount,
    }),
    [state, error, profile, pendingCount, reload, setProfile, updateProfile, refreshPendingCount],
  );

  return <AppStateContext.Provider value={value}>{children}</AppStateContext.Provider>;
}

export function useAppState(): AppState {
  const value = useContext(AppStateContext);
  if (!value) throw new Error('useAppState must be used inside AppStateProvider');
  return value;
}
