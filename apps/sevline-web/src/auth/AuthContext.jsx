import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createContext, useContext } from 'react';
import { api } from '../api/client.js';

const AuthContext = createContext(null);

async function fetchMe() {
  try {
    return (await api('/auth/me')).user;
  } catch (error) {
    if (error.status === 401) return null;
    throw error;
  }
}

export function AuthProvider({ children }) {
  const qc = useQueryClient();
  const me = useQuery({ queryKey: ['me'], queryFn: fetchMe, staleTime: Infinity });

  const signIn = useMutation({
    mutationFn: ({ path, body }) => api(`/auth/${path}`, { method: 'POST', body }),
    onSuccess: ({ user }) => qc.setQueryData(['me'], user),
  });

  const signOut = useMutation({
    mutationFn: () => api('/auth/logout', { method: 'POST' }),
    onSuccess: () => {
      qc.clear();
      qc.setQueryData(['me'], null);
    },
  });

  const value = {
    user: me.data ?? null,
    loading: me.isPending,
    loadError: me.error,
    login: (body) => signIn.mutateAsync({ path: 'login', body }),
    register: (body) => signIn.mutateAsync({ path: 'register', body }),
    logout: () => signOut.mutate(),
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
