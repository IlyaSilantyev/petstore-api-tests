// NFR-02: k6 load smoke against the LOCAL Petstore only (CLAUDE.md rule 2; docs/test-cases/e2e-nfr.md).
//
// Load: 5 VUs for 60 s, no ramp, no think time. Read-only mix during the load phase (no writes: DEV-27).
// setup() creates one pet and one order with random positive 64-bit IDs; teardown() deletes both and checks 404.
// Run through `make load` (perf/k6/run.sh), which checks the target before k6 starts.
//
// 64-bit IDs exceed JavaScript's safe integer range, so IDs are BigInt-generated decimal strings. Request bodies are
// built as text with the ID as a literal, and the exact ID is checked in the raw response body (never JSON.parse).

import { check } from 'k6';
import exec from 'k6/execution';
import http from 'k6/http';

// Rule 2 guard: the only hosts this script may ever send a request to.
const ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'petstore'];

function configBaseUrl() {
  // Fallback when PETSTORE_BASE_URL is not set: base_url from config/local.yaml (path relative to this script).
  const yaml = open('../../config/local.yaml');
  const m = yaml.match(/^base_url:\s*["']?([^"'\s#]+)/m);
  return m ? m[1] : '';
}

const BASE_URL = (__ENV.PETSTORE_BASE_URL || configBaseUrl()).replace(/\/+$/, '');

function randomHex(bytes) {
  const b = new Uint8Array(bytes);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

// make load always passes RUN_ID (one value for every VU); a bare `k6 run` gets a per-process random one, and
// handleSummary reports the value setup() actually used.
const RUN_ID = __ENV.RUN_ID || randomHex(4);

// Returns the host of an http(s) URL, or null when the URL is not a plain http(s) URL.
// Userinfo ("http://localhost@evil") and anything that is not scheme://host[:port][/path] is rejected.
function hostOf(url) {
  const m = /^https?:\/\/([^/?#]*)(?:[/?#]|$)/i.exec(url);
  if (!m || m[1].includes('@')) return null;
  const hm = /^([a-z0-9.-]+)(?::\d{1,5})?$/i.exec(m[1]);
  return hm ? hm[1].toLowerCase() : null;
}

// Random positive 64-bit ID (1 .. 2^63-1) as a decimal string; > 10 so it never hits a seed order (DEV-13).
function randomId() {
  for (;;) {
    const v = BigInt('0x' + randomHex(8)) & ((1n << 63n) - 1n);
    if (v > 10n) return v.toString();
  }
}

const JSON_HEADERS = { 'Content-Type': 'application/json', Accept: 'application/json' };
const GET_PARAMS = { headers: { Accept: 'application/json' }, tags: { phase: 'load' }, timeout: '10s' };

function hasId(body, id) {
  // The top-level "id" key carries exactly this decimal literal (petId/category ids do not match: key is "id").
  return typeof body === 'string' && new RegExp(`[{,]\\s*"id"\\s*:\\s*${id}\\s*[,}]`).test(body);
}

export const options = {
  scenarios: {
    load_smoke: {
      executor: 'constant-vus',
      vus: 5,
      duration: '60s',
      gracefulStop: '10s',
    },
  },
  // Thresholds apply to the load phase only (G4, M4.5): setup() and teardown() requests (creates, deletes, the
  // expected 404s) are tagged phase:setup / phase:teardown and are reported but never gated.
  thresholds: {
    'http_req_failed{phase:load}': ['rate==0'],
    'http_req_duration{phase:load}': ['p(95)<500'],
    // Not in NFR-02: guards against a vacuous pass when the load phase sent nothing.
    'http_reqs{phase:load}': ['count>0'],
  },
  summaryTrendStats: ['avg', 'min', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  // Defence in depth for rule 2: k6 itself refuses to connect to the public site.
  blockHostnames: ['petstore.swagger.io', '*.swagger.io'],
};

export function setup() {
  // Guard first: nothing below sends a request unless the host is allowed.
  const host = hostOf(BASE_URL);
  if (!host || !ALLOWED_HOSTS.includes(host)) {
    exec.test.abort(
      `refusing to load-test '${BASE_URL}': host must be one of ${ALLOWED_HOSTS.join(', ')} (CLAUDE.md rule 2)`,
    );
  }

  const petId = randomId();
  const orderId = randomId();
  const petName = `qa_${RUN_ID}_${randomHex(4)}`;
  const setupParams = { headers: JSON_HEADERS, tags: { phase: 'setup' }, timeout: '10s' };

  const petBody =
    `{"id":${petId},"category":{"id":1,"name":"qa"},"name":"${petName}",` +
    `"photoUrls":["https://example.invalid/qa.png"],"tags":[],"status":"available"}`;
  const pet = http.post(`${BASE_URL}/pet`, petBody, setupParams);
  const petGet = http.get(`${BASE_URL}/pet/${petId}`, setupParams);
  const petOk = check(pet, { 'setup: POST /pet 200': (r) => r.status === 200 }) &&
    check(petGet, { 'setup: GET /pet/{id} returns the exact 64-bit id': (r) => r.status === 200 && hasId(r.body, petId) });
  if (!petOk) {
    http.del(`${BASE_URL}/pet/${petId}`, null, setupParams);
    exec.test.abort(`setup: pet ${petId} not created (POST ${pet.status}, GET ${petGet.status})`);
  }

  const orderBody =
    `{"id":${orderId},"petId":${petId},"quantity":1,"shipDate":"${new Date().toISOString()}",` +
    `"status":"placed","complete":false}`;
  const order = http.post(`${BASE_URL}/store/order`, orderBody, setupParams);
  const orderGet = http.get(`${BASE_URL}/store/order/${orderId}`, setupParams);
  const orderOk = check(order, { 'setup: POST /store/order 200': (r) => r.status === 200 }) &&
    check(orderGet, {
      'setup: GET /store/order/{id} returns the exact 64-bit id': (r) => r.status === 200 && hasId(r.body, orderId),
    });
  if (!orderOk) {
    http.del(`${BASE_URL}/store/order/${orderId}`, null, setupParams);
    http.del(`${BASE_URL}/pet/${petId}`, null, setupParams);
    exec.test.abort(`setup: order ${orderId} not created (POST ${order.status}, GET ${orderGet.status})`);
  }

  console.log(`setup: RUN_ID=${RUN_ID} pet=${petId} (${petName}) order=${orderId} base=${BASE_URL}`);
  return { runId: RUN_ID, petId, orderId };
}

// Load phase: read-only, no think time. Each iteration sends the four GETs once.
export default function (data) {
  const pet = http.get(`${BASE_URL}/pet/${data.petId}`, GET_PARAMS);
  check(pet, {
    'GET /pet/{id} 200': (r) => r.status === 200,
    'GET /pet/{id} exact id': (r) => hasId(r.body, data.petId),
  });
  const order = http.get(`${BASE_URL}/store/order/${data.orderId}`, GET_PARAMS);
  check(order, {
    'GET /store/order/{id} 200': (r) => r.status === 200,
    'GET /store/order/{id} exact id': (r) => hasId(r.body, data.orderId),
  });
  const inv = http.get(`${BASE_URL}/store/inventory`, GET_PARAMS);
  check(inv, { 'GET /store/inventory 200': (r) => r.status === 200 });
  const found = http.get(`${BASE_URL}/pet/findByStatus?status=available`, GET_PARAMS);
  check(found, { 'GET /pet/findByStatus?status=available 200': (r) => r.status === 200 });
}

export function teardown(data) {
  if (!data) return;
  const params = { headers: { Accept: 'application/json' }, tags: { phase: 'teardown' }, timeout: '10s' };
  const gone = { ...params, responseCallback: http.expectedStatuses(404) };
  const order = http.del(`${BASE_URL}/store/order/${data.orderId}`, null, params);
  check(order, { 'teardown: DELETE /store/order/{id} 200': (r) => r.status === 200 });
  const pet = http.del(`${BASE_URL}/pet/${data.petId}`, null, params);
  check(pet, { 'teardown: DELETE /pet/{id} 200': (r) => r.status === 200 });
  check(http.get(`${BASE_URL}/store/order/${data.orderId}`, gone), {
    'teardown: GET /store/order/{id} 404 after delete': (r) => r.status === 404,
  });
  check(http.get(`${BASE_URL}/pet/${data.petId}`, gone), {
    'teardown: GET /pet/{id} 404 after delete': (r) => r.status === 404,
  });
  console.log(`teardown: order ${data.orderId} DELETE ${order.status}; pet ${data.petId} DELETE ${pet.status}`);
}

function fmt(v, digits = 2) {
  return typeof v === 'number' ? v.toFixed(digits) : 'n/a';
}

function thresholdLines(data) {
  const lines = [];
  for (const [name, metric] of Object.entries(data.metrics)) {
    for (const [expr, res] of Object.entries(metric.thresholds || {})) {
      lines.push(`| \`${name}\` | \`${expr}\` | ${res.ok ? 'pass' : 'FAIL'} |`);
    }
  }
  return lines;
}

export function handleSummary(data) {
  const m = data.metrics;
  const dur = (m['http_req_duration{phase:load}'] || {}).values || {};
  const reqs = ((m.http_reqs || {}).values || {}).count || 0;
  const loadReqs = ((m['http_reqs{phase:load}'] || {}).values || {}).count || 0;
  const failRate = ((m['http_req_failed{phase:load}'] || {}).values || {}).rate;
  const checks = (m.checks || {}).values || {};
  const runId = (data.setup_data && data.setup_data.runId) || RUN_ID;
  const allOk = Object.values(m).every((x) => Object.values(x.thresholds || {}).every((t) => t.ok));
  const md = [
    '# k6 load smoke (NFR-02)',
    '',
    `Target: \`${BASE_URL}\`; RUN_ID \`${runId}\`; 5 VUs, 60 s, no ramp, no think time; read-only mix.`,
    '',
    '| Metric | Value |',
    '| --- | --- |',
    `| Requests (all phases) | ${reqs} |`,
    `| Requests (load phase) | ${loadReqs} |`,
    `| Error rate, load phase (\`http_req_failed{phase:load}\`) | ${fmt(typeof failRate === 'number' ? failRate * 100 : undefined, 3)} % |`,
    `| Checks passed / failed | ${checks.passes ?? 'n/a'} / ${checks.fails ?? 'n/a'} |`,
    `| p50, load phase (ms) | ${fmt(dur.med)} |`,
    `| p95, load phase (ms) | ${fmt(dur['p(95)'])} |`,
    `| max, load phase (ms) | ${fmt(dur.max)} |`,
    '',
    '| Threshold metric | Expression | Result |',
    '| --- | --- | --- |',
    ...thresholdLines(data),
    '',
    `Overall: **${allOk ? 'PASS' : 'FAIL'}**`,
    '',
  ].join('\n');
  const outDir = __ENV.K6_REPORT_DIR || 'reports/k6';
  return {
    stdout: `\n${md}\n`,
    [`${outDir}/summary.md`]: md,
  };
}
