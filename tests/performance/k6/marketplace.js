import http from 'k6/http';
import { check, sleep } from 'k6';
import { Counter, Rate, Trend } from 'k6/metrics';

// Safe-by-default: this test only performs public GET requests.
// Production is blocked unless the operator explicitly opts in.
const baseUrl = (__ENV.BASE_URL || '').replace(/\/$/, '');
if (!baseUrl) {
  throw new Error('Set BASE_URL to an isolated staging environment URL.');
}
const parsed = new URL(baseUrl);
const productionHosts = new Set(['kidareh.vercel.app', 'www.kidareh.ir', 'kidareh.ir']);
if (productionHosts.has(parsed.hostname) && __ENV.ALLOW_PRODUCTION !== 'I_HAVE_APPROVAL') {
  throw new Error('Production target blocked. Use staging, or explicitly set ALLOW_PRODUCTION=I_HAVE_APPROVAL after an approved maintenance window.');
}
if (parsed.protocol !== 'https:' && parsed.hostname !== 'localhost' && parsed.hostname !== '127.0.0.1') {
  throw new Error('Use HTTPS except for localhost testing.');
}

const maxVUs = Math.max(1, Number.parseInt(__ENV.MAX_VUS || '100', 10));
const hold = __ENV.HOLD || '2m';
const errors = new Rate('http_errors');
const requestDuration = new Trend('marketplace_request_duration', true);
const failedRequests = new Counter('failed_requests');

export const options = {
  scenarios: {
    marketplace_browse: {
      executor: 'ramping-vus',
      startVUs: 1,
      stages: [
        { duration: '30s', target: Math.min(10, maxVUs) },
        { duration: hold, target: Math.min(10, maxVUs) },
        { duration: '45s', target: Math.min(50, maxVUs) },
        { duration: hold, target: Math.min(50, maxVUs) },
        { duration: '60s', target: maxVUs },
        { duration: hold, target: maxVUs },
        { duration: '30s', target: 0 },
      ],
      gracefulRampDown: '20s',
    },
  },
  thresholds: {
    http_req_failed: ['rate<0.01'],
    http_req_duration: ['p(95)<1200', 'p(99)<2500'],
    checks: ['rate>0.99'],
    http_errors: ['rate<0.01'],
  },
};

function get(path, label) {
  const response = http.get(`${baseUrl}${path}`, {
    tags: { endpoint: label },
    timeout: '15s',
    headers: { 'User-Agent': 'KiDareh-Staging-LoadTest/1.0' },
  });
  requestDuration.add(response.timings.duration, { endpoint: label });
  const ok = check(response, {
    [`${label}: HTTP 200`]: (r) => r.status === 200,
    [`${label}: response not empty`]: (r) => r.body && r.body.length > 0,
  });
  errors.add(!ok);
  if (!ok) failedRequests.add(1, { endpoint: label, status: String(response.status) });
  return response;
}

export default function () {
  // A representative anonymous browsing journey; no OTP, writes, payments,
  // account creation, messages, uploads, or admin operations are triggered.
  get('/', 'home');
  get('/api/categories', 'categories');
  get('/api/stores?limit=20', 'stores_list');
  get('/api/listings?limit=20', 'listings_list');
  get('/api/locations?q=%D8%AA%D9%87%D8%B1%D8%A7%D9%86', 'location_search');
  sleep(1 + Math.random() * 2);
}

export function handleSummary(data) {
  return {
    'load-test-summary.json': JSON.stringify(data, null, 2),
  };
}
