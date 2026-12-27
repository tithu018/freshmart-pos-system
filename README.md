# 🛒 FreshMart POS & Inventory System

FreshMart is a supermarket point-of-sale system built with **React, Spring Boot and PostgreSQL**. Cashiers can find products by barcode, complete a sale and print a receipt. Administrators can track stock movements, manage employees and export sales reports.

A checkout updates the sale and inventory in one database transaction. If a cashier loses the connection after submitting a cart, FreshMart can recover the original sale without deducting stock twice.

[Quick start](#quick-start) · [Architecture](#architecture) · [Checkout](#checkout) · [Monitoring](#monitoring) · [AWS](#aws) · [Documentation](#documentation)

## 📖 Overview

| Workspace | What you can do |
| --- | --- |
| **Cashier** | Search by name, SKU or barcode, select a customer, apply a discount, record payment and reprint receipts for your own sales. |
| **Admin** | Manage products, categories, employees and customers. Adjust stock, review movements and low-stock alerts, and export store-wide reports. |

Both roles use the same login. The backend checks permissions on each request and limits cashiers to their own sales history.

<a id="architecture"></a>
## 🏗️ Architecture

[![FreshMart architecture showing React, NGINX, Spring Security, Spring Boot, PostgreSQL, monitoring, CI and the AWS infrastructure plan](docs/images/FreshMart-Visual.png)](docs/images/FreshMart-Visual.png)

The diagram shows the **local Minikube setup** with optional monitoring. NGINX serves the React app and forwards `/api/` requests to Spring Boot. Spring Security checks access before the application reads or writes PostgreSQL data.

| Environment | Entry point | Scope |
| --- | --- | --- |
| Docker Compose | [localhost:3000](http://localhost:3000) | Frontend, backend and PostgreSQL |
| Minikube + Helm | [localhost:3001](http://localhost:3001) | Local Kubernetes services with optional monitoring |
| AWS | Terraform configuration | Infrastructure plan, with no live deployment documented |

<a id="quick-start"></a>
## 🚀 Quick start

Use **PowerShell**, Git and Docker Desktop running Linux containers. Docker Compose **2.20.3 or newer** is required. The containers include the Java, Node.js and PostgreSQL runtimes.

```powershell
git clone https://github.com/tithu018/freshmart-pos-system.git
cd freshmart-pos-system

# First run only. Generate local credentials in the root .env file.
.\devops\docker\Initialize-DockerEnvironment.ps1

docker compose up --build -d
docker compose ps
```

Once all three services are healthy, open [FreshMart](http://localhost:3000). Read the generated passwords privately from the root `.env` file.

| Workspace | Email | Password variable |
| --- | --- | --- |
| Admin | `admin@freshmart.com` | `BOOTSTRAP_ADMIN_PASSWORD` |
| Cashier | `cashier@freshmart.com` | `BOOTSTRAP_CASHIER_PASSWORD` |

After the initial accounts exist, set `BOOTSTRAP_USERS_ENABLED=false` in `.env` and run `docker compose up -d`. Changing a bootstrap password later does not reset an existing account.

### Try a sale

1. Sign in as Admin. Create a category and a product, then add five units in Inventory.
2. Sign in as Cashier. Find the product by SKU, add two units and complete a cash checkout.
3. Open the receipt in Sales History. Return to Inventory as Admin and verify that three units remain and the sale appears in the movement history.

Use `docker compose logs -f backend` to inspect backend startup. Run `docker compose down` to stop the stack while retaining the database volume. See the [Docker guide](docs/docker.md) for configuration and troubleshooting.

## ⚙️ Technology stack

| Area | Technologies |
| --- | --- |
| Frontend | React 19, JavaScript, Redux Toolkit, Tailwind CSS, Vite |
| Backend | Java 17, Spring Boot 3.5, Spring Security, Maven |
| Database | PostgreSQL 17, Flyway migrations |
| Authentication | JWT, HttpOnly cookies, BCrypt, CSRF tokens |
| Containers | Docker, Docker Compose, NGINX |
| CI and image publishing | GitHub Actions, GitHub Container Registry (GHCR), Jenkins, Trivy |
| Local Kubernetes | Minikube, kubectl, Kustomize, Helm |
| Application metrics | Spring Boot Actuator, Micrometer |
| Cluster metrics | kube-state-metrics, cAdvisor |
| Monitoring and alerting | Prometheus, PromQL, Grafana, Alertmanager |
| Cloud infrastructure | Terraform, AWS VPC, EKS, RDS for PostgreSQL, IAM, Secrets Manager |

<a id="checkout"></a>
## 🧾 Checkout and inventory consistency

Two cashiers can try to buy the last unit of a product at the same time. A slow network can also cause a cashier to retry a sale that already succeeded. FreshMart handles these cases separately.

```mermaid
flowchart TD
    A[Submit cart with a unique key] --> B{Key already committed?}
    B -->|Yes| C{Same user and cart?}
    C -->|Yes| D[Return saved sale]
    C -->|No| E[Return HTTP 409]
    B -->|No| F[Reserve key and lock stock rows in product ID order]
    F --> G{Enough stock?}
    G -->|No| H[Roll back the transaction]
    G -->|Yes| I[Commit sale, line items and stock movements together]
    I --> J[Display receipt]
```

- **Concurrent sales.** The backend locks inventory rows in a consistent order before checking balances. Database constraints prevent negative stock.
- **Network retries.** The client reuses the original idempotency key and payload. The database enforces key uniqueness, including when two requests arrive together.
- **Historical accuracy.** Sale records preserve product and user details so later catalog edits do not rewrite old receipts.

[Checkout design](docs/checkout.md) · [Inventory rules](docs/inventory.md) · [Sales and receipts](docs/sales.md)

## 🔐 Security and credentials

| Control | How FreshMart uses it |
| --- | --- |
| Password storage | BCrypt hashes account passwords. |
| Session access | Spring Security validates a JWT in an HttpOnly, SameSite=Lax cookie scoped to `/api`. |
| CSRF protection | The frontend retrieves a CSRF token and sends it in the `X-CSRF-TOKEN` header for state-changing requests. |
| Authorization | Role checks restrict admin operations. Ownership checks protect individual sales. |
| Secret management | Compose uses a local ignored `.env` file. Kubernetes workloads reference existing Secrets. |
| Monitoring isolation | A separate bearer token protects the metrics endpoint. POS login cookies cannot access it. |

Keep local environment files, generated credentials and tokens out of Git, screenshots and logs. See [authentication and role access](docs/authentication.md).

## 🔌 Selected REST endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/auth/csrf` | Retrieve a CSRF token |
| POST | `/api/auth/login` | Sign in |
| GET | `/api/auth/me` | Restore the signed-in profile |
| GET | `/api/pos/products` | Find active products and available stock |
| GET | `/api/pos/config` | Read tax and checkout limits |
| POST | `/api/checkout` | Commit a sale or replay an existing result |
| GET | `/api/sales/{id}` | Retrieve an authorized sale for a receipt |
| GET | `/api/admin/reports/csv` | Export a filtered sales report |
| GET | `/api/cashier/dashboard` | View cashier activity |

## 🔄 CI and container publishing

| Pipeline | Workflow |
| --- | --- |
| [GitHub Actions](.github/workflows/deploy.yml) | Runs frontend and backend checks, verifies the Compose stack and builds container images. Pushes to `main` publish the images to GHCR when checks pass. |
| [Local Jenkins](Jenkinsfile) | Builds the frontend, backend and Docker images. Trivy scans the source and images, and Jenkins generates a security report and applies a security gate. |

The two pipelines run independently. Publishing a container image does not deploy a new application release to AWS.

## ☸️ Local Kubernetes deployment

Follow these guides in order to run the monitored environment shown in the diagram.

1. [Minikube and Kustomize](devops/kubernetes/README.md) — Prepare the namespace, Secrets, PostgreSQL storage and application services.
2. [Application Helm chart](devops/helm/README.md) — Install the frontend and backend using the existing database, volume and Secrets.
3. [Monitoring chart](devops/monitoring/README.md) — Enable the management listener and install the metrics and alerting services.

After installation, run the following scripts in **separate PowerShell terminals** from the repository root. Leave both terminals open while using the local tunnels.

```powershell
# Terminal 1
.\devops\helm\Open-FreshMartHelm.ps1
```

```powershell
# Terminal 2
.\devops\monitoring\Open-Monitoring.ps1
```

<a id="monitoring"></a>
## 📊 Monitoring and dashboards

Prometheus scrapes each backend pod and evaluates alert rules every **15 seconds**. Grafana uses PromQL to display the results on the **FreshMart | POS Operations** dashboard.

| Source | Signals |
| --- | --- |
| Actuator + Micrometer | HTTP rate, 5xx errors, p95 latency, checkout requests, JVM memory, garbage collection and database pool usage |
| kube-state-metrics | Pod readiness, restart counts and resource limits |
| cAdvisor through the Kubernetes API | Container CPU usage and working memory |

The management listener exposes `GET /actuator/prometheus` on **9091**. The regular REST API on **8081** rejects Actuator requests.

| Local interface | Purpose |
| --- | --- |
| [Grafana dashboard](http://127.0.0.1:3002/d/freshmart-overview) | Inspect API, JVM and cluster performance |
| [Prometheus targets](http://127.0.0.1:9090/targets) | Check scrape health |
| [Prometheus alerts](http://127.0.0.1:9090/alerts) | Inspect pending and firing rules |
| [Alertmanager](http://127.0.0.1:9093) | Review grouped alerts and manage silences |

**Reading the checkout chart.** A successful retry counts as another HTTP request even when it returns the same sale. Use the PostgreSQL-backed sales reports for unique transactions and revenue.

Prometheus retains up to seven days or 4 GB of samples, whichever limit comes first. Grafana and Alertmanager each use a separate persistent volume.

## 🚨 Alerting

[Ten Prometheus rules](devops/monitoring/chart/files/alerts.yml) cover application failures, resource pressure and missing monitoring targets.

| Alert | Severity | Trigger |
| --- | --- | --- |
| FreshMartApplicationDown | 🔴 Critical | Backend scrape fails or all backend targets disappear for 1 min |
| FreshMartHighErrorRate | 🔴 Critical | API 5xx rate exceeds 5% with at least 20 requests in 5 min, sustained for 2 min |
| FreshMartDeploymentUnavailable | 🔴 Critical | Available replicas stay below the desired count for 3 min |
| FreshMartHighLatency | 🟡 Warning | API p95 exceeds 2 seconds for 5 min |
| FreshMartJvmHeapHigh | 🟡 Warning | JVM heap exceeds 85% of its maximum for 5 min |
| FreshMartContainerMemoryHigh | 🟡 Warning | Working memory exceeds 85% of the container limit for 5 min |
| FreshMartContainerCpuHigh | 🟡 Warning | CPU exceeds 90% of the container limit for 5 min |
| FreshMartPodNotReady | 🟡 Warning | A pod remains unready for 3 min |
| FreshMartPodRestarts | 🟡 Warning | More than two restarts in 15 min, sustained for 1 min |
| FreshMartMonitoringTargetDown | 🟡 Warning | kube-state-metrics or cAdvisor is unavailable for 2 min |

Alertmanager groups alerts by name and namespace and persists silences locally. The current configuration uses the local UI only. Email, Slack and other external receivers are not configured.

<a id="aws"></a>
## ☁️ AWS infrastructure with Terraform

The [Terraform modules](devops/terraform/README.md) define the following target environment.

| AWS service | Planned responsibility |
| --- | --- |
| VPC | Separate application and database subnets across availability zones |
| Amazon EKS | Run Kubernetes workloads on managed worker nodes |
| Amazon RDS for PostgreSQL | Store application data in private database subnets |
| IAM | Separate cluster, worker and networking permissions |
| Secrets Manager | Manage the RDS master credential |

**Deployment status.** The repository documents Terraform validation with a mocked AWS provider. It reports no `terraform apply` and no provisioned AWS resources. The [EKS preparation guide](devops/helm/EKS-PREPARATION.md) covers the remaining deployment work.

## 🛠️ Engineering challenges and lessons

| Challenge | Design decision |
| --- | --- |
| A cashier retries after losing the checkout response | Reuse the original request key and return the committed sale. |
| Two carts contain the same products in different orders | Lock stock rows in sorted product-ID order to reduce deadlock risk. |
| A dashboard shows more checkouts than sales | Separate HTTP throughput from the business totals stored in PostgreSQL. |
| Multiple backend replicas expose independent counters | Scrape each pod separately so time series stay consistent. |
| Monitoring needs access without a cashier session | Use a dedicated listener and separate scrape credentials. |

## ⚠️ Current scope and future improvements

FreshMart supports a single store. Cash payments are recorded locally, and card payments are simulated. Refunds, supplier management and multi-store operations are outside the current implementation.

Possible next steps include:

- Add returns and refunds with linked stock movements.
- Connect a payment provider and reconcile payment results with saved sales.
- Add an external alert receiver and an independent uptime check.
- Deploy a staging environment on EKS and verify database backup and recovery.

<a id="documentation"></a>
## 📚 Documentation

[Catalog](docs/catalog.md) · [Inventory](docs/inventory.md) · [Checkout](docs/checkout.md) · [Sales](docs/sales.md) · [Analytics](docs/analytics.md) · [Employees and customers](docs/people.md)

[Docker](docs/docker.md) · [Jenkins](devops/jenkins/README.md) · [Kubernetes](devops/kubernetes/README.md) · [Helm](devops/helm/README.md) · [Monitoring](devops/monitoring/README.md) · [Terraform](devops/terraform/README.md)

## 👨‍💻 Author

**[Tharmarathnam Tithurshan](https://github.com/tithu018)**  
Computer Engineering undergraduate · University of Peradeniya  
Software Engineering · DevOps · Cloud Computing

[Portfolio](https://tithuhh.vercel.app/) · [LinkedIn](https://www.linkedin.com/in/tithurshan-tharmarathnam-b30430291)

⭐ If FreshMart helped you explore transactional checkout or Kubernetes monitoring, consider starring the repository.
