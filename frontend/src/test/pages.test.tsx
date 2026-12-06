import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { delay, http, HttpResponse } from 'msw';
import { describe, expect, it } from 'vitest';
import type { AskResponse, DiscoveryItem, PaginatedList } from '../types/api';
import {
  API,
  fail,
  IDS,
  MOCK_ASK_RESPONSE,
  MOCK_DASHBOARD,
  MOCK_DISCOVERY,
  ok,
} from './mocks/handlers';
import { server } from './mocks/server';
import { renderApp } from './test-utils';

describe('LoginPage', () => {
  it('renders demo notice, quick-fills seeded demo user, and signs in', async () => {
    const user = userEvent.setup();
    renderApp({ route: '/login', authenticated: false });

    expect(
      await screen.findByText(/Demo Authentication — Local\/Development Mode Only/i),
    ).toBeInTheDocument();

    const analystBtn = await screen.findByRole('button', { name: /analyst@echo\.demo/i });
    await user.click(analystBtn);

    expect(screen.getByLabelText(/Email address/i)).toHaveValue('analyst@echo.demo');
    expect(screen.getByLabelText(/Password/i)).toHaveValue('echo-demo-2026');

    await user.click(screen.getByRole('button', { name: /Sign in to Echo/i }));

    expect(await screen.findByRole('heading', { name: /Memory Dashboard/i })).toBeInTheDocument();
  });

  it('shows error panel on invalid credentials', async () => {
    const user = userEvent.setup();
    renderApp({ route: '/login', authenticated: false });

    await user.type(screen.getByLabelText(/Email address/i), 'analyst@echo.demo');
    await user.type(screen.getByLabelText(/Password/i), 'wrong-pass');
    await user.click(screen.getByRole('button', { name: /Sign in to Echo/i }));

    expect(await screen.findByText(/Invalid email or password/i)).toBeInTheDocument();
  });

  it('handles unavailable /auth/demo-users without falsely claiming demo accounts are configured', async () => {
    server.use(
      http.get(`${API}/auth/demo-users`, () =>
        HttpResponse.json(fail('INTERNAL_ERROR', 'Backend unavailable'), { status: 500 }),
      ),
    );
    renderApp({ route: '/login', authenticated: false });

    expect(await screen.findByText(/Demo accounts currently unavailable/i)).toBeInTheDocument();
    expect(screen.queryByText(/Seeded demo accounts \(click to fill\)/i)).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Demo Authentication — Local\/Development Mode Only/i),
    ).not.toBeInTheDocument();
  });

  it('handles 404 /auth/demo-users when demo mode is disabled', async () => {
    server.use(
      http.get(`${API}/auth/demo-users`, () =>
        HttpResponse.json(fail('NOT_FOUND', 'Demo user directory disabled'), { status: 404 }),
      ),
    );
    renderApp({ route: '/login', authenticated: false });

    expect(await screen.findByText(/Demo account directory is disabled by the server/i)).toBeInTheDocument();
    expect(screen.queryByText(/Seeded demo accounts \(click to fill\)/i)).not.toBeInTheDocument();
  });
});

describe('DashboardPage', () => {
  it('renders loading skeleton then API-backed metrics, anomalies, and mode banner', async () => {
    server.use(
      http.get(`${API}/dashboard/summary`, async () => {
        await delay(50);
        return HttpResponse.json(ok(MOCK_DASHBOARD));
      }),
    );

    renderApp({ route: '/' });

    expect(await screen.findByRole('status', { name: /Loading metrics/i })).toBeInTheDocument();

    expect(await screen.findByText('42')).toBeInTheDocument();
    expect(screen.getByText('318')).toBeInTheDocument();
    expect(screen.getByText(/Organizational Anomaly Detection/i)).toBeInTheDocument();
    expect(screen.getByText(/Anomaly Detected/i)).toBeInTheDocument();
    expect(screen.getByText(/99\.9th pct/i)).toBeInTheDocument();
    expect(screen.getByText(/97\.0th pct/i)).toBeInTheDocument();
    expect(screen.getByText(/not a probability/i)).toBeInTheDocument();
    expect(screen.getByText(/echo-isolation-forest-synthetic-v1\.0\.0/i)).toBeInTheDocument();
    expect(screen.getByText(/rules-baseline-v1\.1/i)).toBeInTheDocument();
    expect(screen.getByText(/Human Review Pending/i)).toBeInTheDocument();
    expect(
      screen.getByRole('link', { name: /Atlas Checkout Latency & Connection Pool Exhaustion Alert/i }),
    ).toHaveAttribute('href', `/evidence/${IDS.knowledgeAtlas}`);
    expect(screen.getByText(/Synthetic Demo Dataset/i)).toBeInTheDocument();
    expect(screen.getByText(/Adaption LLM \(Live Inference\)/i)).toBeInTheDocument();
    // Grouped navigation sections in redesigned sidebar
    const primaryNav = screen.getByRole('navigation', { name: /Primary navigation/i });
    expect(within(primaryNav).getByText(/^Overview$/i)).toBeInTheDocument();
    expect(within(primaryNav).getByText(/^Intelligence$/i)).toBeInTheDocument();
    expect(within(primaryNav).getByText(/^Knowledge$/i)).toBeInTheDocument();
    expect(within(primaryNav).getByText(/^Administration$/i)).toBeInTheDocument();
    // Progressive disclosure toggle for model technical metadata
    expect(screen.getByText(/Model diagnostics & feature snapshot/i)).toBeInTheDocument();

    // Clicking "Explain with Adaption" fetches and displays read-only Adaption explanation without altering prediction
    const user = userEvent.setup();
    await user.click(screen.getByRole('button', { name: /Explain with Adaption/i }));
    expect(
      await screen.findByText(/The primary Isolation Forest model flagged Project Atlas/i),
    ).toBeInTheDocument();
    expect(screen.getByText(/PROVIDER: ADAPTION/i)).toBeInTheDocument();
    expect(screen.getByText(/^LIVE INFERENCE$/)).toBeInTheDocument();
    expect(screen.getByText(/650 tokens/i)).toBeInTheDocument();
  });

  it('displays explicit rules-only fallback when Isolation Forest artifact is unavailable', async () => {
    server.use(
      http.get(`${API}/dashboard/summary`, () =>
        HttpResponse.json(
          ok({
            ...MOCK_DASHBOARD,
            anomalies: [
              {
                ...MOCK_DASHBOARD.anomalies[0],
                primary_predictor: 'rules_baseline',
                method: 'rules_baseline_fallback',
                model_version: 'rules-baseline-v1.1',
                model_status: 'unavailable',
                model_unavailable_reason: 'AnomalyModelNotFoundError: artifact not provisioned',
                calibrated_percentile: null,
                raw_anomaly_score: null,
                raw_threshold: null,
                percentile_threshold: null,
                anomaly_score: 0.52,
              },
            ],
          }),
        ),
      ),
    );

    renderApp({ route: '/' });
    expect(await screen.findByText(/Model unavailable — rules-only fallback/i)).toBeInTheDocument();
    expect(screen.getByText(/AnomalyModelNotFoundError: artifact not provisioned/i)).toBeInTheDocument();
  });

  it('renders empty activity and error state cleanly', async () => {
    server.use(
      http.get(`${API}/dashboard/summary`, () =>
        HttpResponse.json(
          ok({
            ...MOCK_DASHBOARD,
            recent_activity: [],
            anomalies: [],
          }),
        ),
      ),
    );

    renderApp({ route: '/' });
    expect(await screen.findByText(/No recent activity matches these filters/i)).toBeInTheDocument();
  });

  it('renders ErrorPanel with request ID on 500 error', async () => {
    server.use(
      http.get(`${API}/dashboard/summary`, () =>
        HttpResponse.json(fail('INTERNAL_ERROR', 'Summary unavailable', [], 'req-dash-500'), {
          status: 500,
        }),
      ),
    );

    renderApp({ route: '/' });
    expect(await screen.findByText(/Summary unavailable/i)).toBeInTheDocument();
    expect(screen.getByText(/req-dash-500/i)).toBeInTheDocument();
  });
});

describe('AskMemoryPage', () => {
  it('validates input, prevents duplicate submit, renders citations, and navigates to evidence viewer', async () => {
    const user = userEvent.setup();
    let askCount = 0;

    server.use(
      http.post(`${API}/ask`, async () => {
        askCount += 1;
        await delay(80);
        return HttpResponse.json(ok(MOCK_ASK_RESPONSE));
      }),
    );

    renderApp({ route: '/ask' });

    const submitBtn = await screen.findByRole('button', { name: /Ask Memory/i });

    // Validation on blank submit
    await user.click(submitBtn);
    expect(await screen.findByText(/at least 3 characters/i)).toBeInTheDocument();
    expect(askCount).toBe(0);

    // Valid submit + rapid double-click prevention
    await user.type(
      screen.getByLabelText(/Research Question/i),
      'What did we learn from previous database failures?',
    );
    await user.click(submitBtn);
    await user.click(submitBtn);

    expect(
      await screen.findByText(/In Project Orion \(June 2026\), connection-pool exhaustion/i),
    ).toBeInTheDocument();
    expect(askCount).toBe(1);
    expect(screen.getByText(/PROVIDER: ADAPTION/i)).toBeInTheDocument();
    expect(screen.getByText(/^LIVE INFERENCE$/)).toBeInTheDocument();
    expect(screen.getByText(/598 total/i)).toBeInTheDocument();

    // Click citation card -> navigates to Evidence Viewer
    const citationLink = screen.getByRole('link', {
      name: /Inspect evidence from Orion Q2 Postmortem/i,
    });
    await user.click(citationLink);

    expect(await screen.findByText(/Cited Knowledge Passage/i)).toBeInTheDocument();
    expect(await screen.findByTestId('evidence-highlight')).toBeInTheDocument();
  });

  it('renders insufficient-evidence banner and never labels response as supported when insufficient_evidence=true', async () => {
    const user = userEvent.setup();
    server.use(
      http.post(`${API}/ask`, () =>
        HttpResponse.json(
          ok<AskResponse>({
            ...MOCK_ASK_RESPONSE,
            confidence: 'supported', // even if backend drifted, UI enforces insufficient when flag is true
            insufficient_evidence: true,
            answer: 'No relevant historical records were found.',
            citations: [],
            follow_up_suggestions: [],
          }),
        ),
      ),
    );

    renderApp({ route: '/ask' });

    await user.type(
      await screen.findByLabelText(/Research Question/i),
      'What happened with quantum billing?',
    );
    await user.click(screen.getByRole('button', { name: /Ask Memory/i }));

    expect(await screen.findByText(/Insufficient supporting evidence/i)).toBeInTheDocument();
    expect(screen.getByText(/Confidence: Insufficient/i)).toBeInTheDocument();
    expect(screen.queryByText(/Confidence: Supported/i)).not.toBeInTheDocument();
  });

  it('displays explicit fallback banner and API error reason when live LLM fails over to extractive mode', async () => {
    const user = userEvent.setup();
    server.use(
      http.post(`${API}/ask`, () =>
        HttpResponse.json(
          ok<AskResponse>({
            ...MOCK_ASK_RESPONSE,
            provider: {
              name: 'adaption->extractive-fallback',
              mode: 'mock',
              model: 'stack/project-echo-memory',
              target_type: 'stack',
              note: 'Live LLM failed or timed out; fell back to deterministic extractive answer.',
              fallback_used: true,
              fallback_reason: 'LLMQuotaError: Adaption API rate limit reached',
              usage: null,
            },
          }),
        ),
      ),
    );

    renderApp({ route: '/ask' });
    await user.type(
      await screen.findByLabelText(/Research Question/i),
      'How did Project Orion fix PostgreSQL pooling?',
    );
    await user.click(screen.getByRole('button', { name: /Ask Memory/i }));

    expect(await screen.findByText(/Live LLM fallback active/i)).toBeInTheDocument();
    expect(screen.getByText(/FALLBACK \(EXTRACTIVE\)/i)).toBeInTheDocument();
    expect(screen.getByText(/LLMQuotaError: Adaption API rate limit reached/i)).toBeInTheDocument();
  });

  it('supports Hybrid Search mode with score_components breakdown', async () => {
    const user = userEvent.setup();
    renderApp({ route: '/ask' });

    await user.click(await screen.findByRole('tab', { name: /Hybrid Search/i }));
    await user.type(screen.getByLabelText(/Hybrid Keyword \+ Semantic Search/i), 'PgBouncer');
    await user.click(screen.getByRole('button', { name: /Run Hybrid Search/i }));

    expect(await screen.findByText(/Combined ranking score/i)).toBeInTheDocument();
    expect(screen.getByText('0.89')).toBeInTheDocument();
    expect(screen.getByText('0.84')).toBeInTheDocument();
  });
});

describe('DiscoveryFeedPage & DiscoveryDetailPage', () => {
  it('shows separate relevance & overlooked scores, does NOT optimistically update before PATCH resolves, and uses ConfirmDialog for Dismiss', async () => {
    const user = userEvent.setup();
    let resolvePatch!: () => void;
    const patchGate = new Promise<void>((resolve) => {
      resolvePatch = resolve;
    });
    let receivedPatchBody: unknown = null;

    server.use(
      http.patch(`${API}/discoveries/:id/feedback`, async ({ request }) => {
        receivedPatchBody = await request.json();
        await patchGate;
        return HttpResponse.json(
          ok<DiscoveryItem>({
            ...MOCK_DISCOVERY,
            status: 'confirmed_useful',
            feedback_at: '2026-12-05T10:35:00Z',
          }),
        );
      }),
    );

    renderApp({ route: '/discoveries' });

    const card = await screen.findByRole('article', {
      name: /Discovery: Orion Connection-Pool Exhaustion Postmortem/i,
    });
    expect(within(card).getByText(/Potentially overlooked knowledge/i)).toBeInTheDocument();
    expect(within(card).getByRole('progressbar', { name: /Relevance score/i })).toHaveAttribute(
      'aria-valuenow',
      '0.91',
    );
    expect(within(card).getByRole('progressbar', { name: /Overlooked score/i })).toHaveAttribute(
      'aria-valuenow',
      '0.74',
    );

    const confirmBtn = within(card).getByRole('button', { name: /Confirm Useful/i });
    await user.click(confirmBtn);

    // Must NOT show Confirmed Useful status badge on the card while PATCH is still pending (non-optimistic)
    expect(within(card).queryByText(/^Confirmed Useful$/i)).not.toBeInTheDocument();

    resolvePatch();

    expect(await within(card).findByText(/^Confirmed Useful$/i)).toBeInTheDocument();
    expect(receivedPatchBody).toEqual({ status: 'confirmed_useful' });
  });

  it('opens ConfirmDialog when dismissing a discovery and sends optional note', async () => {
    const user = userEvent.setup();
    let lastBody: unknown = null;

    server.use(
      http.patch(`${API}/discoveries/:id/feedback`, async ({ request }) => {
        lastBody = await request.json();
        return HttpResponse.json(
          ok<DiscoveryItem>({
            ...MOCK_DISCOVERY,
            status: 'dismissed',
            feedback: 'Different database engine',
          }),
        );
      }),
    );

    renderApp({ route: '/discoveries' });

    await user.click(await screen.findByRole('button', { name: /^Dismiss$/i }));

    const dialog = screen.getByRole('dialog');
    expect(within(dialog).getByText(/Dismiss this discovery\?/i)).toBeInTheDocument();

    await user.type(
      within(dialog).getByLabelText(/Optional feedback note/i),
      'Different database engine',
    );
    await user.click(within(dialog).getByRole('button', { name: /Dismiss Discovery/i }));

    await waitFor(() => {
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    });
    expect(lastBody).toEqual({ status: 'dismissed', feedback: 'Different database engine' });
    expect(await screen.findByText(/Different database engine/i)).toBeInTheDocument();
  });

  it('renders empty state on DiscoveryFeed when backend returns zero items', async () => {
    server.use(
      http.get(`${API}/discoveries`, () =>
        HttpResponse.json(ok<PaginatedList<DiscoveryItem>>({ items: [], next_cursor: null })),
      ),
    );

    renderApp({ route: '/discoveries' });
    expect(await screen.findByText(/No discoveries found/i)).toBeInTheDocument();
  });

  it('renders DiscoveryDetailPage side-by-side comparison and scoring breakdown', async () => {
    renderApp({ route: `/discoveries/${IDS.discovery1}` });

    expect(await screen.findByRole('heading', { name: /Why This Matched/i })).toBeInTheDocument();
    expect(screen.getByText(/Current Trigger Context/i)).toBeInTheDocument();
    expect(screen.getByText(/Historical Record/i)).toBeInTheDocument();
    expect(screen.getByText(/0\.45\*semantic/i)).toBeInTheDocument();
  });
});

describe('TimelinePage & DecisionDetailPage', () => {
  it('updates API query params when project, event_type, and date filters change', async () => {
    const user = userEvent.setup();
    const seenUrls: string[] = [];

    server.use(
      http.get(`${API}/timeline`, ({ request }) => {
        seenUrls.push(request.url);
        return HttpResponse.json(ok({ items: [], next_cursor: null }));
      }),
    );

    renderApp({ route: '/timeline' });

    await screen.findByRole('option', { name: /Project Orion/i });
    await user.selectOptions(screen.getByLabelText(/^Project$/i), IDS.projectOrion);
    await user.selectOptions(screen.getByLabelText(/Event type/i), 'incident');
    await user.type(screen.getByLabelText(/From date/i), '2026-06-01');

    await waitFor(() => {
      const matching = seenUrls.find(
        (url) =>
          url.includes(`project_id=${IDS.projectOrion}`) &&
          url.includes('event_type=incident') &&
          url.includes('from=2026-06-01'),
      );
      expect(matching).toBeTruthy();
    });
  });

  it('switches to Decisions Ledger tab and opens DecisionDetailPage with conflicts and lineage', async () => {
    const user = userEvent.setup();
    renderApp({ route: '/timeline' });

    await user.click(await screen.findByRole('tab', { name: /Decisions Ledger/i }));
    const decisionLink = await screen.findByRole('link', {
      name: /Adopt PgBouncer Transaction Pooling Across Services/i,
    });
    await user.click(decisionLink);

    expect(await screen.findByText(/Decision Statement/i)).toBeInTheDocument();
    expect(screen.getByText(/Supersedes Previous Decision/i)).toBeInTheDocument();
    expect(screen.getByText(/Conflicts & Contradictions/i)).toBeInTheDocument();
    expect(screen.getByText(/Requires human review/i)).toBeInTheDocument();
  });
});

describe('EvidenceViewerPage', () => {
  it('renders highlighted document passage, distinct event_date vs recorded timestamp, and related memories', async () => {
    renderApp({ route: `/evidence/${IDS.knowledgeOrion}` });

    expect(await screen.findByText(/Cited Knowledge Passage/i)).toBeInTheDocument();
    expect(await screen.findByTestId('evidence-highlight')).toBeInTheDocument();
    expect(screen.getByText(/Event date/i)).toBeInTheDocument();
    expect(screen.getByText(/Recorded in Echo/i)).toBeInTheDocument();
    expect(await screen.findByText(/Related Memories \(1\)/i)).toBeInTheDocument();
  });

  it('shows clean Record Unavailable state on 404/ACL restriction without leaking metadata', async () => {
    server.use(
      http.get(`${API}/knowledge/:id`, () =>
        HttpResponse.json(fail('NOT_FOUND', 'Record unavailable or access denied', [], 'req-acl'), {
          status: 404,
        }),
      ),
    );

    renderApp({ route: '/evidence/restricted-record-id' });
    expect(
      await screen.findByRole('heading', { name: /Record unavailable/i }),
    ).toBeInTheDocument();
    expect(screen.queryByText(/Orion Q2 Postmortem/i)).not.toBeInTheDocument();
  });
});

describe('SourcesPage & SettingsPage', () => {
  it('renders honest connector statuses without fabricated OAuth connect buttons', async () => {
    renderApp({ route: '/sources' });

    expect(await screen.findByText(/Manual Document Upload/i)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /Manual Knowledge/i })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: /Email Channels/i })).toBeInTheDocument();
    expect(screen.getByText(/Gmail Connector \(Ag1\)/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Not Configured/i).length).toBeGreaterThanOrEqual(2);
    expect(screen.queryByRole('button', { name: /Connect Gmail/i })).not.toBeInTheDocument();
  });

  it('renders Settings runtime mode, privacy notice, and handles 403 on audit logs gracefully', async () => {
    server.use(
      http.get(`${API}/audit-logs`, () =>
        HttpResponse.json(fail('FORBIDDEN', 'Admin role required to inspect audit logs', [], 'req-403'), {
          status: 403,
        }),
      ),
    );

    renderApp({ route: '/settings' });

    expect(await screen.findByText(/Privacy & Synthetic Data Notice/i)).toBeInTheDocument();
    expect(screen.getByText(/all-MiniLM-L6-v2 \(384d\)/i)).toBeInTheDocument();
    expect(await screen.findByText(/Admin role required to inspect audit logs/i)).toBeInTheDocument();
  });
});
