# Task 16 change inventory

## Existing files modified

- `.gitignore` — exclude private monitoring credentials and runtime artifacts.
- `README.md` — link Task 16 setup.
- `backend/pom.xml` — Actuator and Micrometer Prometheus dependencies, managed by existing Spring Boot.
- `backend/src/main/resources/application.properties` — private management listener, exposure and histogram settings.
- `devops/helm/Chart.yaml` — application chart version 0.2.0 / Tasks 1–16.
- `devops/helm/README.md` — optional monitoring setup link.
- `devops/helm/values.yaml` — opt-in monitoring references, disabled by default.
- `devops/helm/values.schema.json` — validate monitoring options.
- `devops/helm/templates/deployments.yaml` — optional management port and Secret reference.
- `devops/helm/templates/validate.yaml` — local-only monitoring guard.

## Files created

- `backend/src/main/java/com/freshmart/config/MonitoringSecurityConfig.java` — dedicated scrape authorization.
- `backend/src/main/java/com/freshmart/config/MetricsConfig.java` — bounded API labels and no full URL observations.
- `backend/src/test/java/com/freshmart/MonitoringIntegrationTest.java` — real-port security/privacy/metrics tests.
- `devops/helm/templates/monitoring.yaml` — private metrics Service and NetworkPolicy.
- `devops/monitoring/app-values.yaml` — local application monitoring overlay.
- `devops/monitoring/Install-Monitoring.ps1` — guarded setup and credential generation.
- `devops/monitoring/Open-Monitoring.ps1` — loopback access tunnels with cleanup.
- `devops/monitoring/chart/Chart.yaml` — independent monitoring Helm chart.
- `devops/monitoring/chart/values.yaml` — pinned component images and resource/storage settings.
- `devops/monitoring/chart/values.schema.json` — monitoring chart value validation.
- `devops/monitoring/chart/templates/config.yaml` — scraping, rule loading, Grafana provisioning and local alert receiver.
- `devops/monitoring/chart/templates/workloads.yaml` — hardened deployments, private Services and persistent storage.
- `devops/monitoring/chart/templates/rbac.yaml` — pod discovery, node metrics and scoped KSM access.
- `devops/monitoring/chart/templates/networkpolicy.yaml` — monitoring ingress restrictions for supporting CNIs.
- `devops/monitoring/chart/files/alerts.yml` — ten operational alerts.
- `devops/monitoring/chart/files/freshmart.json` — provisioned FreshMart dashboard.
- `devops/monitoring/test-chart.py` — six monitoring chart contract tests.
- `devops/monitoring/test-rules.py` — seventeen Prometheus rule scenarios.
- `devops/monitoring/test-live.py` — real checkout/scrape/Grafana/data-preservation verification.
- `devops/monitoring/test-alerts.py` — safe alert delivery and resolution test.
- `devops/monitoring/README.md` — architecture, setup, access, alert response and operational guidance.
- `devops/monitoring/FILES.md` — this inventory.
- `devops/monitoring/TEST-RESULTS.md` — executed verification and evidence links.

Runtime credentials, logs, checkout fixture references, screenshots and JSON results
are under the ignored, ACL-restricted `devops/monitoring/.local/`. Build/test logs
are under ignored `backend/target/`. They are not source artifacts to commit.

No frontend source, database migrations, Task 13 manifests, Dockerfiles, Jenkins
pipeline, GitHub Actions workflow or Terraform source was changed.
