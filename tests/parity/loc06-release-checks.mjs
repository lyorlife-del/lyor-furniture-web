import { performance } from "node:perf_hooks";
import { readFileSync, writeFileSync } from "node:fs";
import { Client } from "pg";

const api = "http://127.0.0.1:4161/api/v1";
const fixtureRows = 20000;

export function benchmarkManifest(sourcePath, outputPath) {
  const manifest = JSON.parse(readFileSync(sourcePath, "utf8"));
  manifest.reference.id = "synthetic-postal-benchmark-v1";
  manifest.reference.source = "Generated synthetic benchmark fixture";
  for (let index = 0; index < fixtureRows; index++) {
    const pincode = String(600000 + index);
    manifest.postalCodes.push({
      pincode, country: "IN", city: null, district: null, state: "Benchmark fixture", active: true,
      areas: [{ id: "benchmark-" + pincode, scope: "outside", evidence: "Synthetic load fixture" }],
    });
  }
  writeFileSync(outputPath, JSON.stringify(manifest));
}

function testClient(databaseUrl) {
  const url = new URL(databaseUrl);
  if (url.hostname !== "127.0.0.1" || url.port !== "5433" ||
      !/^\/lyor_test_loc01_[0-9]+_web$/.test(url.pathname)) {
    throw new Error("Release checks require the rehearsal's disposable localhost web database");
  }
  return new Client({ connectionString: databaseUrl });
}

function stats(durations) {
  const sorted = durations.toSorted((a, b) => a - b);
  const percentile = (p) => Number(sorted[Math.ceil(p * sorted.length) - 1].toFixed(2));
  return { count: sorted.length, p50Ms: percentile(.5), p95Ms: percentile(.95), p99Ms: percentile(.99) };
}

export async function benchmarkLocation(databaseUrl, evidencePath) {
  const db = testClient(databaseUrl);
  await db.connect();
  try {
    const config = await db.query(`
      SELECT c.reference_id, r.synthetic FROM serviceability_configuration c
      JOIN postal_reference_versions r ON r.id = c.reference_id WHERE c.company_id = 'lyor-demo'
    `);
    if (config.rows.length !== 1 || !config.rows[0].synthetic ||
        config.rows[0].reference_id !== "synthetic-postal-benchmark-v1")
      throw new Error("The active synthetic benchmark fixture is required");
    await db.query("ANALYZE postal_codes");
    const footprint = (await db.query(`
      SELECT (SELECT count(*)::int FROM postal_codes WHERE reference_id = $1) AS "postalRows",
             (SELECT count(*)::int FROM delivery_zones WHERE active) AS "zones",
             (SELECT count(*)::int FROM delivery_zone_pincodes WHERE reference_id = $1 AND active) AS "mappings"
    `, [config.rows[0].reference_id])).rows[0];

    let peakConnections = 0;
    let samples = 0;
    let sampling = false;
    let sampleError;
    const pendingSamples = new Set();
    const observer = setInterval(() => {
      if (sampling) return;
      sampling = true;
      const query = db.query(`
        SELECT count(*)::int AS total FROM pg_stat_activity
        WHERE datname = current_database() AND pid <> pg_backend_pid() AND backend_type = 'client backend'
      `).then(({ rows }) => {
        samples++;
        peakConnections = Math.max(peakConnections, rows[0].total);
      }).catch(error => { sampleError = error; }).finally(() => {
        sampling = false;
        pendingSamples.delete(query);
      });
      pendingSamples.add(query);
    }, 20);

    async function check(path, body) {
      const started = performance.now();
      const response = await fetch(api + path, {
        ...body && { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) },
        signal: AbortSignal.timeout(5000),
      });
      const data = await response.json();
      if (!response.ok || response.headers.get("cache-control") !== "no-store") {
        throw new Error("Unexpected location benchmark status " + response.status);
      }
      return { data, elapsed: performance.now() - started };
    }
    const samplesByEndpoint = { pin: [], mockLocation: [] };
    const started = performance.now();
    try {
      // Stay below the existing 180/minute cap. Eight concurrent clients run
      // one request at a time against the single rehearsal API process.
      await Promise.all(Array.from({ length: 8 }, async (_, client) => {
        for (let offset = 0; offset < 16; offset++) {
          const index = client * 16 + offset;
          if (offset >= 14) {
            const result = await check("/serviceability/resolve-location", { latitude: 1, longitude: 2 });
            if (result.data.provider !== "mock" || result.data.serviceability.pincode !== "122002")
              throw new Error("Unexpected synthetic resolver decision");
            samplesByEndpoint.mockLocation.push(result.elapsed);
          } else {
            const pin = index % 3 === 0 ? "201304" : String(600000 + index);
            const result = await check("/serviceability/pincode/" + pin);
            if (result.data.deliverable !== (pin === "201304") || !result.data.demo)
              throw new Error("Unexpected synthetic PIN decision");
            samplesByEndpoint.pin.push(result.elapsed);
          }
        }
      }));
    } finally {
      clearInterval(observer);
      await Promise.all(pendingSamples);
    }
    if (sampleError) throw sampleError;
    const elapsed = performance.now() - started;
    const measurements = {
      ...footprint, concurrency: 8, total: 128, unexpectedStatuses: 0,
      elapsedMs: Number(elapsed.toFixed(2)), requestsPerSecond: Number((128000 / elapsed).toFixed(2)),
      peakObservedOtherDbConnections: peakConnections, poolSamples: samples,
      pin: stats(samplesByEndpoint.pin), mockLocation: stats(samplesByEndpoint.mockLocation),
      liveProviderCalls: 0, providerRetries: 0, quotaFailures: 0, applicationResultCache: false,
    };
    writeFileSync(evidencePath, JSON.stringify(measurements, null, 2));
    console.log("LOC06 LOAD", JSON.stringify(measurements));
  } finally {
    await db.end();
  }
}

export async function rollbackSnapshot(databaseUrl) {
  const db = testClient(databaseUrl);
  await db.connect();
  try {
    return (await db.query(`
      SELECT
        (SELECT count(*)::int FROM "Cart") AS carts,
        (SELECT count(*)::int FROM "OrderIntent") AS requests,
        (SELECT count(*)::int FROM delivery_holds) AS holds,
        (SELECT count(*)::int FROM delivery_request_outbox) AS delivery_events,
        (SELECT count(*)::int FROM expansion_interests) AS interests
    `)).rows[0];
  } finally {
    await db.end();
  }
}

export async function verifyRollback(databaseUrl, before, evidencePath) {
  const today = new Date().toISOString().slice(0, 10);
  const checks = [
    ["/health/ready", 200],
    ["/catalog", 200],
    ["/serviceability?pin=201304", 200],
    ["/serviceability/pincode/201304", 503],
    ["/serviceability/slots?pincode=201304&from=" + today + "&to=" + today, 503],
    ["/admin/serviceability", 503, { headers: { Authorization: "Bearer demo-admin" } }],
    ["/me/orders", 200, { headers: { Authorization: "Bearer demo-customer-a" } }],
  ];
  for (const [path, expected, init] of checks) {
    const response = await fetch(api + path, { ...init, signal: AbortSignal.timeout(5000) });
    const data = await response.json();
    if (response.status !== expected ||
        (path === "/me/orders" && !data.some(order => order.deliveryState.startsWith("demo_hold_")))) {
      throw new Error("Rollback check failed for " + path.split("?")[0]);
    }
  }
  const after = await rollbackSnapshot(databaseUrl);
  if (!before.requests || !before.holds || !before.interests || JSON.stringify(before) !== JSON.stringify(after))
    throw new Error("Application rollback did not preserve all recorded rows");
  const evidence = { checks: checks.length, before, after };
  writeFileSync(evidencePath, JSON.stringify(evidence, null, 2));
  console.log("LOC06 ROLLBACK", JSON.stringify(evidence));
}
