import { act, fireEvent, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { IngestionJob } from '../types/api';
import { API, IDS, MOCK_JOBS, ok } from './mocks/handlers';
import { server } from './mocks/server';
import { renderApp } from './test-utils';

afterEach(() => {
  vi.useRealTimers();
});

describe('DocumentsPage upload validation & exponential backoff job polling', () => {
  it('rejects unsupported file extensions and files larger than 5 MB client-side', async () => {
    renderApp({ route: '/documents' });

    const input = (await screen.findByLabelText(
      /Choose document to upload/i,
    )) as HTMLInputElement;

    const badExtFile = new File(['hello'], 'archive.exe', { type: 'application/octet-stream' });
    fireEvent.change(input, { target: { files: [badExtFile] } });
    expect(await screen.findByText(/Unsupported file type/i)).toBeInTheDocument();

    const oversizedBytes = new Uint8Array(5 * 1024 * 1024 + 10);
    const largePdf = new File([oversizedBytes], 'huge.pdf', { type: 'application/pdf' });
    fireEvent.change(input, { target: { files: [largePdf] } });
    expect(await screen.findByText(/File exceeds the 5 MB limit/i)).toBeInTheDocument();
  });

  it('uploads valid document and polls job status with exponential backoff (1s -> 2s -> 4s)', async () => {
    let pollIndex = 0;
    const pollStates: IngestionJob[] = [
      {
        ...MOCK_JOBS.items[0],
        job_id: 'job-poll-1',
        document_title: 'atlas-incident.md',
        status: 'queued',
        stage: 'validation',
        knowledge_units_count: null,
      },
      {
        ...MOCK_JOBS.items[0],
        job_id: 'job-poll-1',
        document_title: 'atlas-incident.md',
        status: 'processing',
        stage: 'embedding',
        knowledge_units_count: null,
      },
      {
        ...MOCK_JOBS.items[0],
        job_id: 'job-poll-1',
        document_title: 'atlas-incident.md',
        status: 'processing',
        stage: 'discovery',
        knowledge_units_count: 4,
      },
      {
        ...MOCK_JOBS.items[0],
        job_id: 'job-poll-1',
        document_title: 'atlas-incident.md',
        status: 'completed',
        stage: 'completed',
        knowledge_units_count: 4,
      },
    ];

    server.use(
      http.post(`${API}/documents/upload`, () =>
        HttpResponse.json(
          ok({
            job_id: 'job-poll-1',
            document_id: IDS.docAtlas,
            status: 'queued',
            deduplicated: false,
          }),
          { status: 202 },
        ),
      ),
      http.get(`${API}/ingestion/jobs/job-poll-1`, () => {
        const snapshot = pollStates[Math.min(pollIndex, pollStates.length - 1)];
        pollIndex += 1;
        return HttpResponse.json(ok(snapshot));
      }),
    );

    renderApp({ route: '/documents' });

    // Wait for initial page hydration with real timers, then engage fake timers for polling backoff
    const input = (await screen.findByLabelText(
      /Choose document to upload/i,
    )) as HTMLInputElement;

    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout', 'Date'] });

    const validMd = new File(['# Atlas incident notes'], 'atlas-incident.md', {
      type: 'text/markdown',
    });
    fireEvent.change(input, { target: { files: [validMd] } });

    const uploadBtn = screen.getByRole('button', { name: /Upload & Queue Ingestion/i });
    await act(async () => {
      fireEvent.click(uploadBtn);
      await new Promise((resolve) => setImmediate(resolve));
      await new Promise((resolve) => setImmediate(resolve));
    });

    // Poll #1 fires immediately on JobProgress mount
    expect(pollIndex).toBe(1);
    expect(screen.getByText(/Current stage: Validation/i)).toBeInTheDocument();

    // Advance 900ms — backoff is 1000ms, so poll #2 must not have fired yet
    await act(async () => {
      await vi.advanceTimersByTimeAsync(900);
    });
    expect(pollIndex).toBe(1);

    // Advance remaining 100ms (total 1000ms) -> poll #2 fires
    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
      await new Promise((resolve) => setImmediate(resolve));
    });
    expect(pollIndex).toBe(2);
    expect(screen.getByText(/Current stage: Embedding/i)).toBeInTheDocument();

    // Next backoff is 2000ms
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1900);
    });
    expect(pollIndex).toBe(2);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
      await new Promise((resolve) => setImmediate(resolve));
    });
    expect(pollIndex).toBe(3);

    // Next backoff is 4000ms -> reaches completed
    await act(async () => {
      await vi.advanceTimersByTimeAsync(3900);
    });
    expect(pollIndex).toBe(3);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(100);
      await new Promise((resolve) => setImmediate(resolve));
    });
    expect(pollIndex).toBe(4);
    expect(screen.getByText(/Knowledge units: 4/i)).toBeInTheDocument();

    // After terminal state, further time advancement must NOT poll again
    await act(async () => {
      await vi.advanceTimersByTimeAsync(20_000);
    });
    expect(pollIndex).toBe(4);
  });
});

describe('Accessibility & Responsive Layout', () => {
  it('renders semantic landmarks, skip link, and Escape-closable mobile navigation drawer', async () => {
    const user = userEvent.setup();
    renderApp({ route: '/' });

    expect(await screen.findByRole('main')).toBeInTheDocument();
    expect(screen.getByRole('navigation', { name: /Primary navigation/i })).toBeInTheDocument();
    expect(screen.getByRole('banner')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Skip to main content/i })).toHaveAttribute(
      'href',
      '#main-content',
    );

    const toggleBtn = screen.getByRole('button', { name: /Toggle navigation menu/i });
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'false');

    await user.click(toggleBtn);
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('dialog', { name: /Mobile navigation menu/i })).toBeInTheDocument();

    await user.keyboard('{Escape}');
    expect(toggleBtn).toHaveAttribute('aria-expanded', 'false');
  });
});
