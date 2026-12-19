# Phase 06 — GCP staging

## Entry

Phase 05 accepted and staging project, region, access, and budget approved.

## Implementation

Update `infra/`, `.github/workflows/`, and standalone Next.js build configuration for independent web, API, and worker artifacts. Configure staging service identities, secrets, networking and observability through approved GCP configuration.

## Acceptance and rollback

Verify health, ingress and private connectivity, startup, instance scaling, queue latency, idle and loaded worker cost, Celery shutdown and redelivery, and prior-revision rollback. Record resource and workload assumptions with the cost evidence.

Incompatible revisions or unbounded worker cost block rollout. Revert to the previous compatible staging revision and reconcile outstanding tasks.

Record changed paths and actual commands and outcomes in the [implementation history](../DEVELOPMENT_CHANGELOG.md). Stop for phase acceptance.

## Shared staging deployment preflight

On 2026-12-01 the user requested an initial shared deployment on `lyor-furniture-rental` for team access and Odoo webhook integration. The only signed-in Google Cloud CLI identity could not describe the project or its billing link. The Cloud Run service listing returned `SERVICE_DISABLED` for the Cloud Run Admin API. The CLI listed one open billing account, and the intended credits account remains unverified. No cloud resources or billing links were changed.

The existing container definition builds the legacy local demo API. The FastAPI settings allow development and test demo modes, and the current Odoo webhook accepts only the authorized loopback database or an isolated test database. A shared staging deployment needs independent web and FastAPI images, an isolated PostgreSQL database, protected team access and an authenticated webhook ingress. Verify the staging receiver with a sandbox event before connecting an Odoo sender. The local configuration and backup files stay out of the cloud build context.

After the authorized user signed in, the CLI verified that the target project is active and that `15040804081` is its project number. Billing remains disabled, and the intended billing account, region and staging budget await confirmation. Cloud commands use the explicit furniture project ID because the CLI default is the Atlas production project.

Use the following PowerShell commands from the repository root to build the independent Linux container images. The web image uses standalone output, and the FastAPI image installs runtime dependencies from the existing lockfile. Both listen on the Cloud Run port. Staged Odoo attachments and local secrets are excluded from these builds.

```powershell
docker build --platform linux/amd64 -f infra/Dockerfile.web -t lyor-web:staging-preflight .
docker build --platform linux/amd64 -f infra/Dockerfile.fastapi -t lyor-fastapi:staging-preflight .
```

Both image builds passed. The first local integration smoke attempt used a Docker network hostname and Alembic refused it under the existing local database guard. The retry used an isolated PostgreSQL container sharing loopback with FastAPI on port 5433. A clean Alembic upgrade, FastAPI database readiness, the Next.js catalogue proxy and the homepage render then passed. Cloud infrastructure, team access and the remote webhook remain unverified. A dedicated staging database guard and authenticated ingress are required for them.

## Private Taiwan storefront preview

On 2026-12-01 billing was verified as active for `lyor-furniture-rental`. The user selected Taiwan (`asia-east1)). Enabled the required project APIs, provisioned the regional Docker repository and separate runtime identities, and stored the staging proxy and webhook credentials separately in Secret Manager.

Cloud Run revision `lyor-staging-web-00001-6dg` serves the private preview at [LYOR staging](https://lyor-staging-web-15040804081.asia-east1.run.app). The service scales between zero and two instances. The smoke check returned HTTP 200 with an authenticated Google identity and HTTP 403 without one. Additional team access awaits user or group principals. An authorized Cloud Run invoker can open the preview via PowerShell:

```powershell
gcloud.cmd run services proxy lyor-staging-web --region=asia-east1 --project=lyor-furniture-rental
```

The FastAPI artifact is built and published as `fastapi:staging-20261201-2`. The staging profile requires the dedicated Cloud SQL socket and separate webhook and storefront proxy credentials. It disables demo identities and commercial writes. The local Python run passed 93 tests and skipped 18 that require separate test infrastructure. An initial compatibility check exposed a middleware dependency on ASGI lifespan state. The correction passed the rerun.

Automatic approval rejected the proposed persistent Cloud SQL instance because its recurring cost and staging budget had not been explicitly confirmed. The catalogue request returns HTTP 503 pending the database and API. Cloud SQL, its migration job, the remote FastAPI revision and the Odoo webhook remain pending. Further Phase 06 capacity and rollout evidence remains open.

## Public storefront access

On 2026-12-01 the user approved public access to `lyor-staging-web`. Disabled the Cloud Run Invoker IAM check on that service in `asia-east1`. An unauthenticated request to the [public storefront](https://lyor-staging-web-15040804081.asia-east1.run.app) returned HTTP 200. The catalogue still returned HTTP 503 pending the staging database and FastAPI. Custom domain mapping awaits the user's domain setup.

## GitHub Actions deployment on main

Pull requests and pushes to `main` run the verification workflow. The legacy job checks the workspace, database, OpenAPI and browsers. The FastAPI job regenerates the OpenAPI contract and runs the isolated database and browser suite. A push to `main` in `lyorlife-del/lyor-furniture-web` deploys after both jobs pass. The deployment builds the web and API containers and publishes both with commit SHA tags to the Taiwan Artifact Registry. It deploys the web image by digest to a revision without live traffic, checks the tagged revision for an HTTP 200 homepage, then promotes it after checking that its commit still matches `main`.

Workload Identity Federation uses provider `projects/15040804081/locations/global/workloadIdentityPools/lyor-github-staging/providers/lyor-main` and deployer identity `lyor-staging-deployer@lyor-furniture-rental.iam.gserviceaccount.com`. Google Cloud restricts trust to GitHub repository ID `1465242788`, owner ID `236472340`, pushes to `refs/heads/main` and the reusable staging deployment workflow. The deployer can push to the `lyor-staging` repository and update the existing storefront service using its current runtime identity. The GitHub job uses the `staging` environment and short-lived credentials. FastAPI images are published for the pending database-backed service. Database migrations and worker deployment remain separate release steps.

Review the GitHub Actions run for a push to `main`, then compare the deployed revision in Cloud Run with the job summary. If a promoted revision needs rollback, select the previous compatible revision under **Cloud Run → lyor-staging-web → Revisions → Manage traffic** and assign it 100% of traffic.

Local rehearsal `1796128102918` passed 111 FastAPI tests and 31 browser journeys. The first run exposed a staging test fixture inheriting the shared demo-mode flag, so the fixture now sets staging mode explicitly. Both Linux images built. API contract drift checks and workflow validation passed. The rollout dry run verified promotion, stale-commit handling before and after the homepage check, and preservation of current traffic after GitHub API or smoke-check failures. The GCP provider and scoped permissions are active. Hosted OIDC exchange and revision promotion await the first push containing these workflows on `main`.

## Staging database, private API and first Odoo import

The staging Cloud SQL instance `lyor-staging-pg` in `asia-east1` ran the migration in execution `lyor-staging-migrate-n6cnd` after correcting the database URL format and quote secret length. The first FastAPI revision used the default Compute identity and was denied access to Secret Manager. Revision `lyor-staging-api-00002-r2k` runs under the dedicated staging API identity with scoped secret access. Authenticated database readiness returned HTTP 200 and anonymous health returned HTTP 403.

Odoo job execution `lyor-staging-odoo-reconcile-wzcjn` imported seven templates and reported a failure on template 1274. The single-template retry `lyor-staging-odoo-reconcile-dhbvw` imported that template successfully. An Odoo read confirmed that template 1274 had first-level approval only. The authenticated rentals API returned the three approved pilot products. The Living filter included Harnest Armchair. Cassie returned four variants and a catalogue image served as `image/webp` with HTTP 200. The import used read-only calls to Odoo and wrote to staging PostgreSQL.

The hosted storefront catalogue proxy still returned HTTP 503. Connecting the storefront requires a Cloud Run Invoker grant for its service identity and a Google-signed ID token on server requests, in addition to the existing staging proxy credential. Native Odoo webhook delivery, recurring reconciliation and end-to-end storefront verification remain open. Use `lyor-staging-api-00002-r2k` as the rollback target for subsequent API revisions. Retain the migrated schema and imported catalogue when reverting a revision.

## Connect the staging storefront to FastAPI

The `lyor-staging-web` identity has Cloud Run Invoker on `lyor-staging-api` and Secret Accessor on `lyor-staging-proxy`. The storefront server uses a shared request function for page rendering and the `/api` proxy. When `LYOR_CLOUD_RUN_API_AUDIENCE` is set, it obtains and caches a short-lived Google ID token and sends it in `X-Serverless-Authorization`. The audience is the FastAPI service origin. `API_URL` points to that origin with `/api/v1`, and `LYOR_STAGING_PROXY_SECRET` references the existing proxy secret. Staging uses the canonical storefront origin for `WEB_ORIGIN`, which the proxy uses for its same-origin check.

The Linux web build, lint, TypeScript check and workspace unit tests passed. Both OpenAPI generators completed without contract drift. Isolated verification passed 113 FastAPI tests, 31 Playwright journeys and 15 legacy database tests. A tagged revision with no traffic passed catalogue and media proxy checks, showed Harnest in the Living filter, returned four Cassie variants, and returned HTTP 401 for an anonymous admin request. Chrome verified the listing and product image at desktop and mobile widths. Revision `lyor-staging-web-00003-giq` now serves the staging storefront, and Chrome verified all three approved listings and Cassie's image on its usual URL. The temporary revision tag was removed after verification.

To roll back the storefront, route traffic to `lyor-staging-web-00001-6dg` and leave the API and staging database in place. That earlier storefront revision predates the private API connection. The catalogue pilot did not exercise live ordering, native webhook delivery or scheduled reconciliation.

## Odoo publication and variant updates

The `lyor-staging-odoo-reconcile` Cloud Scheduler trigger invokes the existing reconciliation job every five minutes. It uses `lyor-odoo-scheduler`, whose Invoker grant is scoped to that job. The job runs under the existing API identity with a four-minute task timeout. Each pass uses read-only Odoo requests and reconciles into staging PostgreSQL. The first regular scheduled execution, `lyor-staging-odoo-reconcile-lxbx4`, succeeded and skipped all eight unchanged templates. Native Studio delivery remains a separate integration route.

Revision `lyor-staging-api-00003-fur` handles authoritative publication and variant updates. Revision `lyor-staging-web-00006-zoq` consumes the updated contract. To roll back, pause the scheduler, switch traffic to `lyor-staging-api-00002-r2k` and `lyor-staging-web-00003-giq`, and restore the job's prior FastAPI image before resuming runs. Retain the existing catalogue database and image rows.

## GitHub Actions rollout for the API and Odoo job

`.github/workflows/verify.yml` verifies pull requests. After those changes reach `main`, both verification jobs must pass before `.github/workflows/deploy-staging.yml` calls `scripts/deploy-staging.sh`. The deploy script publishes both images under the commit SHA and deploys by digest. It verifies the private API candidate using a Google ID token, then checks database readiness, catalogue responses and Odoo images through the tagged storefront before moving storefront traffic. It updates the reconciliation job to the same FastAPI digest and checks the usual staging storefront URL after promotion.

The rollout saves the active traffic assignments and the job's previous image. A failed check after a change restores that state and removes the temporary revision tags. The deployer has Cloud Run Developer scoped to the existing staging API, storefront and Odoo job, and Service Account User on the two existing runtime identities. The main-only GitHub identity provider, Cloud SQL credentials, scheduler configuration and job runtime identity continue to use their existing GCP bindings. Schema migrations remain a separately approved operation.

Actionlint, Bash syntax validation and nine mocked rollout scenarios passed. The scenarios include successful promotion, superseded commits, image publication failure, catalogue or media verification failure, job update failure and rollback after storefront promotion. The Odoo flags release already serves staging from the manually published images. Scheduled execution `lyor-staging-odoo-reconcile-x75jp` applied the unpublish of Nordic Bed (3592). The read-only Odoo check confirmed that its publication checkbox is off, and staging returned HTTP 404 for its detail API. The first hosted run of the expanded workflow awaits a merge to `main` and can be checked in GitHub Actions under **Verify local marketplace**.

## Odoo Active status on the storefront

FastAPI revision `lyor-staging-api-00006-teg` exposes the projected Active value, and storefront revision `lyor-staging-web-00009-tex` displays the corresponding availability status. The tagged revisions passed API and desktop and mobile browser checks before promotion, and the usual staging catalogue URL returned the new field afterward. The five-minute reconciliation continues to supply the source flag. Roll back the display change by routing the storefront to `lyor-staging-web-00006-zoq` and the API to `lyor-staging-api-00003-fur`.

## Incremental Odoo rollout

Follow the [incremental sync runbook](odoo-incremental-sync.md#staging-setup-and-cutover) to provision the private Scheduler and Cloud Tasks path, migrate the staging database, run read-only discovery, then switch from the legacy five-minute full scan. The retained Cloud Run job provides the daily audit and manual recovery. The current staging resource configuration is the rollback baseline.
