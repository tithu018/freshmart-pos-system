[CmdletBinding()]
param([switch]$SkipBuild)
$ErrorActionPreference = 'Stop'
$repo = (Resolve-Path (Join-Path $PSScriptRoot '../..')).Path
if ((git -C $repo branch --show-current) -ne 'main') { throw 'Task 16 must run on main.' }
function Invoke-Checked {
    param([string]$Program, [string[]]$Arguments)
    & $Program @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Program failed (exit $LASTEXITCODE)." }
}
if ((helm version --short) -notmatch '^v4\.') { throw 'This script requires Helm 4.' }
Invoke-Checked minikube @('status', '-p', 'freshmart')
$nodes = kubectl --context=freshmart get nodes -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $nodes.items.Count -ne 1 -or $nodes.items[0].metadata.name -ne 'freshmart') {
    throw 'Only the existing freshmart Minikube profile is supported.'
}
$config = kubectl --context=freshmart -n freshmart get configmap freshmart-helm-config -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $config.data.DB_NAME -ne 'freshmart_kubernetes_test' -or $config.data.DB_HOST -ne 'postgres') {
    throw 'Install Task 14 first. Only the existing isolated local database is supported.'
}
Invoke-Checked helm @('lint', (Join-Path $repo 'devops/helm'), '--strict', '-f', (Join-Path $PSScriptRoot 'app-values.yaml'))
Invoke-Checked helm @('lint', (Join-Path $PSScriptRoot 'chart'), '--strict')
$local = Join-Path $PSScriptRoot '.local'
New-Item -ItemType Directory -Force -Path $local | Out-Null
$identity = [Security.Principal.WindowsIdentity]::GetCurrent().Name
& icacls $local /inheritance:r /grant:r "${identity}:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { throw 'Could not restrict monitoring credential files.' }
function New-RandomCredential {
    $bytes = New-Object byte[] 48
    $rng = [Security.Cryptography.RandomNumberGenerator]::Create()
    try { $rng.GetBytes($bytes); [Convert]::ToBase64String($bytes) } finally { $rng.Dispose() }
}
$existing = kubectl --context=freshmart -n freshmart get secret freshmart-monitoring-secrets --ignore-not-found -o json
if ($LASTEXITCODE -ne 0) { throw 'Could not inspect monitoring Secret.' }
if ($existing) {
    $secret = ($existing -join "`n") | ConvertFrom-Json
    $token = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($secret.data.MONITORING_TOKEN))
    $password = [Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($secret.data.GRAFANA_ADMIN_PASSWORD))
    if ($token.Length -lt 32 -or $password.Length -lt 32) { throw 'Existing monitoring credentials are invalid; automatic rotation is refused.' }
} else {
    $token = New-RandomCredential
    $password = New-RandomCredential
    @{
        apiVersion = 'v1'; kind = 'Secret'; type = 'Opaque'
        metadata = @{name = 'freshmart-monitoring-secrets'; namespace = 'freshmart'}
        stringData = @{MONITORING_TOKEN = $token; GRAFANA_ADMIN_PASSWORD = $password}
    } | ConvertTo-Json -Depth 5 -Compress | kubectl --context=freshmart create -f -
    if ($LASTEXITCODE -ne 0) { throw 'Could not create monitoring Secret.' }
}
# Only the Grafana login is saved locally. Scrape credentials remain in Kubernetes.
@{username = 'freshmart-admin'; password = $password} | ConvertTo-Json | Set-Content -Encoding UTF8 (Join-Path $local 'grafana-credentials.json')
$token = $null
$password = $null
if (!$SkipBuild) {
    Invoke-Checked docker @('build', '-t', 'freshmart-backend:task16', (Join-Path $repo 'backend'))
}
Invoke-Checked minikube @('-p', 'freshmart', 'image', 'load', 'freshmart-backend:task16', '--overwrite=true')
# Preserve previously supplied Helm values and record the rollback revision without secrets.
$status = helm status freshmart-helm --kube-context freshmart -n freshmart -o json | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Cannot inspect existing application release.' }
@{applicationRevision = $status.version} | ConvertTo-Json | Set-Content (Join-Path $local 'previous-revision.json')
Invoke-Checked helm @('upgrade', 'freshmart-helm', (Join-Path $repo 'devops/helm'), '--kube-context', 'freshmart', '-n', 'freshmart',
    '--reuse-values', '-f', (Join-Path $PSScriptRoot 'app-values.yaml'), '--wait', '--rollback-on-failure', '--timeout', '10m', '--history-max', '10')
Invoke-Checked helm @('upgrade', '--install', 'freshmart-monitoring', (Join-Path $PSScriptRoot 'chart'), '--kube-context', 'freshmart', '-n', 'freshmart',
    '--wait', '--rollback-on-failure', '--timeout', '10m', '--history-max', '10')
Write-Output 'Task 16 monitoring is ready. Run Open-Monitoring.ps1 in another PowerShell terminal.'
Write-Output 'Grafana login is stored in the ACL-restricted .local/grafana-credentials.json file.'
