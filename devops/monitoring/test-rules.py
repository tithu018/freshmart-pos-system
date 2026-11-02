"""Exercise actual Prometheus alert expressions with synthetic samples, never POS faults."""
import pathlib
import subprocess
import tempfile
import yaml

ROOT = pathlib.Path(__file__).resolve().parent
rules_text = (ROOT / 'chart/files/alerts.yml').read_text().replace('__NAMESPACE__', 'freshmart').replace('__APP_RELEASE__', 'freshmart-helm')
rules = {r['alert']: r for group in yaml.safe_load(rules_text)['groups'] for r in group['rules']}
tests = []


def case(name, series, at, alerts, extra=None):
    """Expected alert names/labels are supplied by each scenario, not inferred from PromQL."""
    labels = extra or {}
    rule = rules[name]
    expected = [] if not alerts else [{'exp_labels': {**rule.get('labels', {}), **labels},
                                     'exp_annotations': rule['annotations']}]
    tests.append({'name': name + (' fires' if alerts else ' stays inactive') + ' at ' + at,
                  'interval': '1m', 'input_series': [{'series': key, 'values': value} for key, value in series.items()],
                  'alert_rule_test': [{'eval_time': at, 'alertname': name, 'exp_alerts': expected}]})


target = 'up{job="freshmart-backend"}'
case('FreshMartApplicationDown', {target: '0+0x12'}, '0m', False)
case('FreshMartApplicationDown', {target: '0+0x12'}, '2m', True, {'job': 'freshmart-backend'})
case('FreshMartApplicationDown', {}, '2m', True, {'job': 'freshmart-backend'})
case('FreshMartApplicationDown', {target: '1+0x12'}, '10m', False)
case('FreshMartApplicationDown', {target: '0 0 0 1 1 1'}, '5m', False)
requests = 'http_server_requests_seconds_count{job="freshmart-backend",uri="/api/checkout",status="%s"}'
case('FreshMartHighErrorRate', {requests % '200': '0+90x15', requests % '500': '0+10x15'}, '10m', True)
case('FreshMartHighErrorRate', {requests % '200': '0+1x15', requests % '500': '0+1x15'}, '10m', False)
case('FreshMartHighErrorRate', {requests % '200': '0+99x15', requests % '500': '0+1x15'}, '10m', False)
case('FreshMartHighErrorRate', {requests % '200': '0+90x15', requests % '403': '0+10x15'}, '10m', False)
case('FreshMartHighLatency', {
    'http_server_requests_seconds_bucket{job="freshmart-backend",uri="/api/checkout",le="1"}': '0+10x15',
    'http_server_requests_seconds_bucket{job="freshmart-backend",uri="/api/checkout",le="5"}': '0+100x15',
    'http_server_requests_seconds_bucket{job="freshmart-backend",uri="/api/checkout",le="+Inf"}': '0+100x15'}, '10m', True)
case('FreshMartDeploymentUnavailable', {
    'kube_deployment_status_replicas_available{namespace="freshmart",deployment="freshmart-helm-backend"}': '0+0x12',
    'kube_deployment_spec_replicas{namespace="freshmart",deployment="freshmart-helm-backend"}': '1+0x12'}, '5m', True,
    {'namespace': 'freshmart', 'deployment': 'freshmart-helm-backend'})
case('FreshMartJvmHeapHigh', {
    'jvm_memory_used_bytes{job="freshmart-backend",namespace="freshmart",pod="backend-test",area="heap"}': '90+0x12',
    'jvm_memory_max_bytes{job="freshmart-backend",namespace="freshmart",pod="backend-test",area="heap"}': '100+0x12'}, '6m', True,
    {'namespace': 'freshmart', 'pod': 'backend-test'})
container_labels = 'namespace="freshmart",pod="backend-test",container="backend"'
extra = {'namespace': 'freshmart', 'pod': 'backend-test', 'container': 'backend'}
case('FreshMartContainerMemoryHigh', {
    'container_memory_working_set_bytes{' + container_labels + '}': '90+0x12',
    'kube_pod_container_resource_limits{' + container_labels + ',resource="memory",unit="byte"}': '100+0x12'}, '6m', True, extra)
case('FreshMartContainerCpuHigh', {
    'container_cpu_usage_seconds_total{' + container_labels + '}': '0+57x15',
    'kube_pod_container_resource_limits{' + container_labels + ',resource="cpu",unit="core"}': '1+0x15'}, '10m', True, extra)
case('FreshMartPodNotReady', {'kube_pod_status_ready{namespace="freshmart",pod="backend-test",condition="true"}': '0+0x12'},
     '4m', True, {'namespace': 'freshmart', 'pod': 'backend-test', 'condition': 'true'})
case('FreshMartPodRestarts', {'kube_pod_container_status_restarts_total{' + container_labels + '}': '0 0 1 2 3 4 4 4 4'}, '6m', True, extra)
case('FreshMartMonitoringTargetDown', {'up{job="kube-state-metrics"}': '0+0x12', 'up{job="kubernetes-cadvisor"}': '1+0x12'},
     '3m', True, {'job': 'kube-state-metrics'})

with tempfile.TemporaryDirectory(prefix='freshmart-rules-') as folder:
    path = pathlib.Path(folder)
    (path / 'alerts.yml').write_text(rules_text)
    (path / 'tests.yml').write_text(yaml.safe_dump({'rule_files': ['alerts.yml'], 'evaluation_interval': '1m', 'tests': tests}))
    for args in (['check', 'rules', '/tests/alerts.yml'], ['test', 'rules', '/tests/tests.yml']):
        subprocess.run(['docker', 'run', '--rm', '--network=none', '--mount', f'type=bind,source={folder},target=/tests,readonly',
                        '--entrypoint', '/bin/promtool', 'prom/prometheus:v3.15.1', *args], check=True)
print(f'PASS: {len(tests)} alert scenarios, including missing targets, recovery, low traffic and 4xx exclusion')
