import { http, HttpResponse } from 'msw';
import { describe, expect, it, vi } from 'vitest';
import { api, ApiError, onUnauthorized, setAuthToken } from '../services/api';
import { API, fail } from './mocks/handlers';
import { server } from './mocks/server';

describe('API client error mapping & envelope handling', () => {
  it('maps 401 UNAUTHENTICATED and notifies unauthorized listeners', async () => {
    setAuthToken('expired-token');
    const onUnauth = vi.fn();
    const unsubscribe = onUnauthorized(onUnauth);

    server.use(
      http.get(`${API}/projects`, () =>
        HttpResponse.json(fail('UNAUTHENTICATED', 'Token expired', [], 'req-401'), {
          status: 401,
        }),
      ),
    );

    try {
      await expect(api.getProjects()).rejects.toMatchObject({
        status: 401,
        code: 'UNAUTHENTICATED',
        message: 'Token expired',
        requestId: 'req-401',
      });
      expect(onUnauth).toHaveBeenCalledTimes(1);
    } finally {
      unsubscribe();
    }
  });

  it('maps 403 FORBIDDEN distinctly', async () => {
    server.use(
      http.get(`${API}/audit-logs`, () =>
        HttpResponse.json(fail('FORBIDDEN', 'Admin role required', [], 'req-403'), {
          status: 403,
        }),
      ),
    );

    await expect(api.getAuditLogs()).rejects.toMatchObject({
      status: 403,
      code: 'FORBIDDEN',
      message: 'Admin role required',
      requestId: 'req-403',
    });
  });

  it('maps 404 NOT_FOUND distinctly', async () => {
    server.use(
      http.get(`${API}/knowledge/:id`, () =>
        HttpResponse.json(fail('NOT_FOUND', 'Record unavailable', [], 'req-404'), {
          status: 404,
        }),
      ),
    );

    await expect(api.getKnowledge('missing-id')).rejects.toMatchObject({
      status: 404,
      code: 'NOT_FOUND',
      requestId: 'req-404',
    });
  });

  it('maps 409 CONFLICT for invalid discovery state transition', async () => {
    server.use(
      http.patch(`${API}/discoveries/:id/feedback`, () =>
        HttpResponse.json(
          fail('CONFLICT', 'Cannot transition from resolved to dismissed', [], 'req-409'),
          { status: 409 },
        ),
      ),
    );

    await expect(
      api.submitDiscoveryFeedback('disc-1', { status: 'dismissed' }),
    ).rejects.toMatchObject({
      status: 409,
      code: 'CONFLICT',
      requestId: 'req-409',
    });
  });

  it('maps 422 VALIDATION_ERROR with field-level details', async () => {
    server.use(
      http.post(`${API}/ask`, () =>
        HttpResponse.json(
          fail(
            'VALIDATION_ERROR',
            'Request validation failed',
            [{ field: 'question', message: 'Question must not be blank' }],
            'req-422',
          ),
          { status: 422 },
        ),
      ),
    );

    try {
      await api.askMemory({ conversation_id: null, question: '' });
      expect.fail('Expected ApiError to be thrown');
    } catch (err) {
      expect(err).toBeInstanceOf(ApiError);
      const apiErr = err as ApiError;
      expect(apiErr.status).toBe(422);
      expect(apiErr.code).toBe('VALIDATION_ERROR');
      expect(apiErr.requestId).toBe('req-422');
      expect(apiErr.details).toEqual([
        { field: 'question', message: 'Question must not be blank' },
      ]);
    }
  });

  it('maps 429 RATE_LIMITED and parses Retry-After header', async () => {
    server.use(
      http.post(`${API}/ask`, () =>
        HttpResponse.json(fail('RATE_LIMITED', 'Rate limit exceeded', [], 'req-429'), {
          status: 429,
          headers: { 'Retry-After': '45' },
        }),
      ),
    );

    await expect(
      api.askMemory({ conversation_id: null, question: 'Pool issue?' }),
    ).rejects.toMatchObject({
      status: 429,
      code: 'RATE_LIMITED',
      retryAfter: 45,
      requestId: 'req-429',
    });
  });

  it('maps 500 INTERNAL_ERROR with request ID', async () => {
    server.use(
      http.get(`${API}/dashboard/summary`, () =>
        HttpResponse.json(fail('INTERNAL_ERROR', 'Database timeout', [], 'req-500'), {
          status: 500,
        }),
      ),
    );

    await expect(api.getDashboardSummary()).rejects.toMatchObject({
      status: 500,
      code: 'INTERNAL_ERROR',
      message: 'Database timeout',
      requestId: 'req-500',
    });
  });
});
