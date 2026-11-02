# Task 16 verification — 31 October 2026

Executed on Windows PowerShell, on `main`, against the existing local `freshmart`
Minikube profile (Kubernetes 1.36.1, 4 CPUs / 4096 MiB). No AWS resources, Terraform
apply, EKS deployment, commit or push was performed. Task 17 was not started.

## Final result

**Task 16 is complete for the requested local Minikube/Helm deployment.** Both Helm
releases are deployed: `freshmart-helm` revision 4 and `freshmart-monitoring`
revision 5. All nine application/database/monitoring deployments are available.
All monitoring Services are ClusterIP. Prometheus, Grafana and Alertmanager PVCs
are bound independently of the original PostgreSQL PVC.

| Check | Result |
|---|---|
| Branch / initial changes | `main`; initial working tree clean; no branch change |
| Final backend Docker build | **71 tests passed**, zero failures/errors; image `freshmart-backend:task16` built and loaded |
| Isolated local Maven verification | **71 tests passed** with local `.env` import disabled |
| Frontend regression tests | **60 Node tests + 18 component tests passed** |
| Frontend production build | Passed; no frontend source changes |
| Existing Helm contracts | **11 passed**, including local and offline EKS rendering |
| Monitoring chart contracts | **6 passed**, including private Services, RBAC, provisioning and stat-card frame checks |
| Helm lint | Both charts passed |
| Deployed Prometheus config | `promtool check config` passed; ten alert rules valid |
| Synthetic rule scenarios | **17 passed**, covering all ten alerts plus recovery, duration, absent targets, low traffic and 4xx exclusion |
| Real collection | Backend, kube-state-metrics, cAdvisor and Prometheus: **4/4 targets UP** |
| Management authorization | Missing/wrong token denied; valid token on API port denied; `/actuator/env` denied |
| Actual metrics | Process CPU, JVM memory, request counters/histograms, readiness, restart counters, container CPU and memory returned real series |
| POS checkout | Admin/Cashier login, session cookies, CSRF/role enforcement, catalog, stock-in, cash/card checkout, totals and idempotent replays passed |
| Checkout metric correlation | Successful checkout HTTP counter increased by **4**: two sales plus two idempotent replays; stock reduced only once per sale |
| Metrics privacy | Test product/sale IDs, emails, query values, passwords, scrape token and auth cookies absent from scrape |
| Grafana data source | Provisioned datasource health OK; **23 dashboard queries** successful through Grafana's proxy |
| Browser verification | Actual Grafana login and rendering passed; **23 query responses**, zero query errors and zero browser runtime errors |
| Safe live alert | Synthetic rule fired in Prometheus, reached Alertmanager, then was removed and resolved; no POS fault injected |
| Data preservation | Pre-upgrade row hashes unchanged in eight business tables; original Task 13 deployment/PVC/Secret UIDs unchanged |
| Final dashboard values | One backend target, **9 ready pods**, zero API 5xx rate and zero firing alerts; headline cards display one value each |
| Source checks | Python and PowerShell syntax checks passed; `git diff --check` clean |

Final readings are live samples, not constants in the dashboard. The recorded final
API rate was approximately 0.302 requests/second and p95 approximately 9.37 ms.
Values will change as traffic and the five-minute rate window change. Successful
checkout `increase()` is extrapolated, so its dashboard value can be fractional.

## Dashboard evidence

These are real screenshots from the running Grafana dashboard, not mockups:

- [Service health and API traffic](.local/dashboard-overview.png)
- [JVM and database pool metrics](.local/dashboard-jvm.png)
- [Kubernetes resource usage and pod health](.local/dashboard-kubernetes.png)
- [Alert section](.local/dashboard-alerts.png)

Machine-readable evidence remains in the ignored `.local` directory:
`live-results.json`, `browser-results.json`, `alert-results.json`,
`preservation-results.json` and `final-dashboard-values.json`. Screenshots and
runtime evidence are local review artifacts, not committed assets.

The pre-upgrade baseline contained five categories, five products, five inventory
rows, thirteen stock movements, eight sales, eight sale items, zero customers and
two users. All were preserved. Verification added new isolated test fixtures and
left them in `freshmart_kubernetes_test`; it did not delete or rewrite old records.

## Issues found and resolved

- The initial host Maven run encountered the repository's database safety guard
  because a pre-existing backend `.env` affected test profile configuration. No
  store database was touched. Disabling that import for the test invocation
  restored isolated H2 execution; Docker tests also passed independently.
- Grafana's first startup exceeded the original liveness window. Startup probes
  now allow initialization, and unnecessary automatic plugin downloads are
  disabled. Final monitoring pods are healthy without restarts.
- Windows PowerShell treated kubectl's informational stderr stream messages as
  terminating errors. The access script now records native output in local logs
  and checks the process exit status. All three local tunnels were verified.
- Visual inspection caught duplicate headline values caused by requesting both
  instant and range frames. Stat panels now use one range result, with regression
  coverage. The ready-pod headline also excludes samples older than 45 seconds
  to avoid counting stale pod series after a Prometheus restart.

## Remaining limits

There are **no blocking implementation or test failures**. The setup is local and
single-replica. Alerts are delivered to the private Alertmanager UI; no external
email/Slack receiver or independent monitoring watchdog is configured.

The existing Minikube `kindnet` CNI does not enforce NetworkPolicy. The policies
are supplied for supporting CNIs; actual controls here are ClusterIP Services,
loopback kubectl tunnels, Grafana authentication and the backend scrape token.
Internal HTTP and the powerful local `nodes/proxy` permission are documented in
the [setup guide](README.md). This is not a production/EKS deployment claim.

The FreshMart UI, database migrations, Task 13 manifests, Dockerfiles, Jenkins,
GitHub Actions and Terraform source are unchanged. All changes remain uncommitted
on `main`; [FILES.md](FILES.md) lists the source files created or modified.
