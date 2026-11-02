[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$jobs = @()
$local = Join-Path $PSScriptRoot '.local'
if (!(Test-Path -LiteralPath $local)) { throw 'Run Install-Monitoring.ps1 first.' }
try {
    foreach ($entry in @(
        @{Service='freshmart-monitoring-prometheus'; Ports='9090:9090'},
        @{Service='freshmart-monitoring-grafana'; Ports='3002:3000'},
        @{Service='freshmart-monitoring-alertmanager'; Ports='9093:9093'}
    )) {
        $log = Join-Path $local ('access-' + $entry.Service + '.log')
        $jobs += Start-Job -ArgumentList $entry.Service, $entry.Ports, $log -ScriptBlock {
            param($service, $ports, $log)
            # kubectl writes informational stream messages to stderr. In Windows
            # PowerShell these are NativeCommandError records, not failed tunnels.
            $ErrorActionPreference = 'Continue'
            kubectl --context=freshmart -n freshmart port-forward --address=127.0.0.1 "service/$service" $ports > $log 2>&1
            if ($LASTEXITCODE -ne 0) { throw 'Port-forward failed.' }
        }
    }
    Write-Output 'Prometheus: http://127.0.0.1:9090 | Grafana: http://127.0.0.1:3002 | Alerts: http://127.0.0.1:9093'
    Write-Output 'Keep this terminal open. Ctrl+C closes all three local port-forwards.'
    while ($true) {
        foreach ($job in $jobs) {
            Receive-Job $job
            if ($job.State -in @('Failed', 'Completed', 'Stopped')) { throw 'A port-forward stopped. Rerun this script after checking the pods and local ports.' }
        }
        Start-Sleep -Seconds 2
    }
} finally {
    $jobs | Stop-Job
    $jobs | Remove-Job -Force
}
