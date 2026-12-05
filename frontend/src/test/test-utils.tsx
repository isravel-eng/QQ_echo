import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, type RenderOptions } from '@testing-library/react';
import type { ReactNode } from 'react';
import { MemoryRouter } from 'react-router';
import { AppRoutes } from '../App';
import { AuthProvider } from '../contexts/AuthContext';
import { setAuthToken } from '../services/api';

interface RenderAppOptions extends Omit<RenderOptions, 'wrapper'> {
  route?: string;
  authenticated?: boolean;
}

export function createTestQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: false,
        gcTime: 0,
      },
      mutations: {
        retry: false,
      },
    },
  });
}

export function renderApp(options: RenderAppOptions = {}) {
  const { route = '/', authenticated = true, ...renderOptions } = options;

  if (authenticated) {
    window.sessionStorage.setItem('echo_session_token', 'mock-jwt-token-for-tests');
    setAuthToken('mock-jwt-token-for-tests');
  } else {
    window.sessionStorage.removeItem('echo_session_token');
    setAuthToken(null);
  }

  const queryClient = createTestQueryClient();

  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <AuthProvider>
          <MemoryRouter initialEntries={[route]}>{children}</MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>
    );
  }

  return {
    queryClient,
    ...render(<AppRoutes />, { wrapper: Wrapper, ...renderOptions }),
  };
}
