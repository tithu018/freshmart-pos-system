# Task 16: FreshMart monitoring

This local Minikube setup adds Prometheus, Grafana, Alertmanager and namespace-scoped
kube-state-metrics alongside the existing Task 14 Helm application. It preserves
Task 13 resources, PostgreSQL, its PVC and credentials, the FreshMart UI, Jenkins
and GitHub Actions. It performs no AWS or Terraform operations.

## How metrics flow

```mermaid
flowchart LR
  POS[FreshMart API :8081] --> M[Actuator + Micrometer :9091]
  P[Prometheus] -->|Bearer token /actuator/prometheus| M
  P --> K[kube-state-metrics: pod readiness, restarts, limits]
  P -->|TLS verified Kubernetes API proxy| C[cAdvisor: container CPU and memory]
  G[Grafana] -->|Provisioned data source| P
  P -->|Alert rules| A[Alertmanager: private local UI]
```

The backend exposes only `GET /actuator/prometheus` on its separate management
listener. The normal API port rejects Actuator requests even with a valid scrape
token. POS cookies cannot scrape; the monitoring token cannot authenticate to POS.
Without a token of at least 32 characters, scraping fails closed. Outside this
opt-in Helm setup the listener binds to `127.0.0.1`.

Prometheus discovers each running Helm backend pod separately, so adding replicas
does not produce a load-balanced, mixed counter. Scrapes and rule evaluations run
every 15 seconds. It retains at most seven days / 4 GB of samples on a separate
5 GiB PVC. Grafana and Alertmanager have separate 1 GiB PVCs. These monitoring PVCs
carry Helm's `keep` annotation; uninstall does not erase monitoring history.

## Windows PowerShell setup

Prerequisites: Docker Desktop with Linux containers, Java 17 for local Maven tests,
Helm 4, kubectl, Minikube, Python, and completed local Tasks 13–14. The existing
`freshmart` profile and `freshmart_kubernetes_test` database must be available.
Keep the prior `devops/kubernetes/.local/.env` file for test logins.

From the repository root:

```powershell
git branch --show-current       # must say main
git status --short
Start-Process 'C:\Program Files\Docker\Docker\Docker Desktop.exe' -WindowStyle Hidden
# Wait until docker version can connect to the Linux daemon.
docker version
minikube start -p freshmart --driver=docker --cpus=4 --memory=4096 --kubernetes-version=v1.36.1
kubectl --context=freshmart -n freshmart get deployments
.\devops\monitoring\Install-Monitoring.ps1
```

The installer guards the branch, Minikube node identity and database configuration.
It generates independent random scrape and Grafana credentials, sends them to a
Kubernetes Secret over stdin, and reuses an existing Secret without rotating it.
No secret is passed in Helm values, command arguments or ConfigMaps. The local
Grafana credentials file is Git-ignored and restricted to your Windows account.

The backend Docker build runs its full test suite. The installer loads
`freshmart-backend:task16`, upgrades `freshmart-helm` with `--reuse-values`, and
installs `freshmart-monitoring` into the same namespace. It never upgrades the
independently managed Task 13 backend/frontend or PostgreSQL. The old application
Helm revision is recorded in `.local/previous-revision.json` for rollback.

If you already built the final image, use `Install-Monitoring.ps1 -SkipBuild`.
The first installation downloads the pinned monitoring images. Allow time for
image pulls; if an install rolls back, resolve the pull/network problem and rerun.

## Access

Run this in a separate PowerShell terminal and leave it open:

```powershell
.\devops\monitoring\Open-Monitoring.ps1
```

| Interface | Local address | Authentication |
|---|---|---|
| Grafana dashboard | http://127.0.0.1:3002/d/freshmart-overview | `freshmart-admin`, generated password |
| Prometheus targets | http://127.0.0.1:9090/targets | Local authenticated kubectl tunnel |
| Prometheus alerts | http://127.0.0.1:9090/alerts | Local authenticated kubectl tunnel |
| Alertmanager | http://127.0.0.1:9093 | Local authenticated kubectl tunnel |

Copy the Grafana password without printing it:

```powershell
$login = Get-Content .\devops\monitoring\.local\grafana-credentials.json | ConvertFrom-Json
$login.password | Set-Clipboard
# Paste into Grafana, then clear the clipboard if desired:
Set-Clipboard -Value ''
$login = $null
```

Open the existing POS separately with `devops/helm/Open-FreshMartHelm.ps1` at
http://localhost:3001. Ctrl+C stops the monitoring tunnels. Tunnels can disconnect
when monitoring pods restart; rerun `Open-Monitoring.ps1` after a Helm upgrade.

The provisioned **FreshMart | POS Operations** dashboard includes service health,
API rate/status codes, 5xx percentage, p95 latency by route, checkout request
throughput, process CPU, JVM heap/non-heap memory, live threads, GC pauses, database
pool usage, container CPU/working memory/limits, pod readiness, restarts and alerts.
It uses actual PromQL queries and refreshes every 15 seconds. The dashboard source
is `chart/files/freshmart.json`; edit it in Git and upgrade the monitoring release.
It is intentionally read-only in Grafana to avoid configuration drift.

Checkout panels count successful **HTTP requests**, including idempotent replays,
not unique sales, payment values or revenue. `increase()` extrapolates and can
produce fractional counts. A quiet system can have zero traffic; rates need at
least two samples, and latency requires requests. Empty alert history is normal
when nothing is pending or firing. No data is fabricated to fill empty panels.

## Verification

```powershell
python -m pip install -r .\devops\helm\requirements-test.txt
helm lint .\devops\helm --strict
helm lint .\devops\monitoring\chart --strict
python .\devops\helm\test-chart.py
python .\devops\monitoring\test-chart.py
python .\devops\monitoring\test-rules.py
python .\devops\monitoring\test-live.py
python .\devops\monitoring\test-alerts.py
```

`test-live.py` opens temporary loopback tunnels automatically. It verifies all
scrape targets, management authorization, Prometheus metrics, Grafana's real
provisioned data source and dashboard queries. It performs cash/card checkout and
idempotent retries through the existing UI API proxy, using **new test products and
sales only**. It hashes records before/after to verify existing data in eight
business tables is unchanged. Test fixtures remain in the isolated test database.
It checks that fixture IDs, emails, query strings, passwords and auth cookies are
absent from the raw scrape. Local evidence is written under `.local/`.

`test-rules.py` uses Prometheus's `promtool` in an isolated container with synthetic
samples. It covers all ten rules, duration gates, missing targets, recovery,
low-traffic suppression and 4xx exclusion. `test-alerts.py` temporarily enables
one `vector(1)` rule, confirms it fires and reaches Alertmanager, then removes it
in `finally` and verifies resolution. Only monitoring pods restart. It does not
stop the POS, kill pods, induce errors, exhaust memory or send external messages.
If the test process is forcibly terminated, clean up with:

```powershell
helm upgrade freshmart-monitoring .\devops\monitoring\chart --kube-context freshmart -n freshmart --reuse-values --set testAlert=false --wait
```

Backend and frontend regression checks:

```powershell
Push-Location backend
# Prevent a local .env profile from overriding isolated test configuration.
.\mvnw.cmd -B -ntp '-Dspring.config.import=optional:classpath:no-local-env.properties' verify
Pop-Location
Push-Location frontend
npm test
npm run build
Pop-Location
```

Useful Prometheus queries:

```promql
up{job="freshmart-backend"}
sum(rate(http_server_requests_seconds_count{job="freshmart-backend",uri=~"/api/.*"}[5m]))
sum(http_server_requests_seconds_count{job="freshmart-backend",uri="/api/checkout",status="200"})
kube_pod_status_ready{namespace="freshmart",condition="true"}
increase(kube_pod_container_status_restarts_total{namespace="freshmart"}[15m])
sum by (pod) (rate(container_cpu_usage_seconds_total{namespace="freshmart",container!="",container!="POD"}[5m]))
```

## Alerts and response

| Alert | Condition / duration | Suggested response |
|---|---|---|
| ApplicationDown | Scrape fails or all backend targets disappear, 1 min | Check pods, token and target error |
| HighErrorRate | API 5xx >5%, at least 20 requests/5 min, held 2 min | Inspect local application/DB logs |
| HighLatency | API p95 >2 seconds, 5 min | Inspect DB pool, CPU and GC |
| DeploymentUnavailable | Available replicas below desired, 3 min | Inspect readiness, scheduling and image pulls |
| JvmHeapHigh | Heap >85% of max, 5 min | Inspect GC and allocation |
| ContainerMemoryHigh | Working memory >85% of container limit, 5 min | Inspect memory pressure before OOM |
| ContainerCpuHigh | CPU >90% of container limit, 5 min | Inspect sustained load and limits |
| PodNotReady | Pod unready, 3 min | Inspect events and readiness |
| PodRestarts | More than two restarts/15 min, held 1 min | Inspect previous logs and exit reasons |
| MonitoringTargetDown | KSM/cAdvisor down or absent, 2 min | Inspect exporter, TLS and RBAC |

All names are prefixed `FreshMart`. The alerts appear in Prometheus, Grafana and
Alertmanager; Alertmanager groups them by name/namespace and retains silences on
its PVC. **No email, Slack or external receiver is configured.** The local UI
receiver is deliberate; external notification delivery needs a destination and
separate secret configuration. Monitoring cannot notify if Prometheus itself is
down; an independent external watchdog is outside this local task.

## Security and operational limits

- All five added Services are ClusterIP. No Ingress, NodePort, LoadBalancer or
  Docker host port is created. Access binds explicitly to `127.0.0.1`.
- The management token is independently generated, compared in constant time,
  and scoped to one GET endpoint. Actuator env/config/heapdump endpoints are not
  exposed. No customer data, authentication headers, body fields, full URLs or
  query strings are metric labels. Route variables are templates; pre-controller
  API failures use the fixed `/api/unmatched` label.
- NetworkPolicies restrict management scraping and monitoring inter-service
  access **when the CNI supports enforcement**. The existing Minikube `kindnet`
  does not enforce NetworkPolicy. ClusterIP isolation, local tunnels, Grafana
  login and the backend scrape token remain the controls on this local cluster.
  Do not treat the policies as tenant isolation on this profile.
- Prometheus can discover pods and read node cAdvisor through the API proxy.
  `nodes/proxy` is a powerful permission, intentionally limited to this local
  cluster. KSM can list/watch only pods/deployments in `freshmart`; neither
  service account can read Secrets. Grafana/Alertmanager have no API token.
- Transport inside this local cluster uses HTTP for application scrapes and
  monitoring UIs; the Kubernetes API connection verifies TLS. Do not reuse this
  chart for an untrusted/shared or remote production cluster without TLS and
  enforced network isolation. This task never deploys it to AWS EKS.
- Generated Kubernetes Secrets are not encrypted by this chart. Protect your
  local kubeconfig and Docker/Minikube host. Never commit `.local`, credentials,
  exported Secrets or dashboard session state.
- Changing the Secret alone does not rotate Grafana's existing database login.
  Use Grafana's authenticated password-change flow, update your private recovery
  copy and Secret, and restart pods for token changes. The installer never
  silently rotates existing credentials.
- These are single-replica local monitoring services, not a high-availability
  service. PVCs survive restarts but are not an external backup.

## Troubleshooting and rollback

```powershell
kubectl --context=freshmart -n freshmart get pods,services,pvc
kubectl --context=freshmart -n freshmart logs deployment/freshmart-monitoring-prometheus --tail=40
kubectl --context=freshmart -n freshmart logs deployment/freshmart-monitoring-kube-state-metrics --tail=40
helm history freshmart-helm --kube-context freshmart -n freshmart
```

For an application scrape 401, verify the backend and Prometheus reference the
same Secret and that the backend runs the Task 16 image. For cAdvisor errors,
check the node-proxy RBAC and API server certificate; do not disable TLS checking.
For missing container usage, inspect cAdvisor target health; KSM reports object
state and limits, not live CPU/memory usage. A stopped Minikube profile must be
started before port-forward can work. Grafana credentials are established on
first use of its PVC; reusing a different Secret does not reset its password.

To remove monitoring integration, choose the recorded pre-Task-16 application
revision and run `helm rollback freshmart-helm <revision> --kube-context freshmart
-n freshmart --wait`, then `helm uninstall freshmart-monitoring --kube-context
freshmart -n freshmart`. Monitoring PVCs and the externally created Secret remain
for recovery. No command here deletes PostgreSQL or its PVC.

See [TEST-RESULTS.md](TEST-RESULTS.md) for executed checks and dashboard evidence,
and [FILES.md](FILES.md) for the change inventory.

Implementation references: [Spring Boot 3.5 metrics](https://docs.spring.io/spring-boot/3.5/reference/actuator/metrics.html),
[Prometheus configuration](https://prometheus.io/docs/prometheus/latest/configuration/configuration/),
[Prometheus rule tests](https://prometheus.io/docs/prometheus/latest/configuration/unit_testing_rules/),
[Grafana provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/).
