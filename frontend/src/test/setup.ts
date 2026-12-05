import '@testing-library/jest-dom/vitest';
import { cleanup } from '@testing-library/react';
import { afterAll, afterEach, beforeAll } from 'vitest';
import { setAuthToken } from '../services/api';
import { server } from './mocks/server';

beforeAll(() => {
  server.listen({ onUnhandledFrame: 'error' });
});

afterEach(() => {
  cleanup();
  server.resetHandlers();
  setAuthToken(null);
  window.sessionStorage.clear();
});

afterAll(() => {
  server.close();
});
