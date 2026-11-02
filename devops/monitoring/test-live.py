"""Real Minikube scrape/dashboard/checkout checks. Creates only new test fixtures.

Requires Install-Monitoring.ps1. Credentials are read in memory and never printed.
Uses the existing Task 14 test credentials; binds temporary forwards to loopback.
"""
import base64
import contextlib
import importlib.util
import json
import os
import pathlib
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent
LOCAL = ROOT / '.local'


def run(args, stdin=None):
    return subprocess.run(args, input=stdin, capture_output=True, text=True, check=True, timeout=300).stdout.strip()


def kube(*args, stdin=None):
    return run(['kubectl', '--context=freshmart', '-n', 'freshmart', *args], stdin)


def fetch(url, headers=None, expected=200, raw=False):
    try:
        response = urllib.request.urlopen(urllib.request.Request(url, headers=headers or {}), timeout=30)
    except urllib.error.HTTPError as error:
        response = error
    with response:
        assert response.status == expected, f'HTTP status {response.status}, expected {expected}'
        data = response.read().decode()
        return data if raw else json.loads(data)


@contextlib.contextmanager
def forward(service, remote_port, local_port=0):
    with socket.socket() as sock:
        if local_port and sock.connect_ex(('127.0.0.1', local_port)) == 0:
            yield f'http://localhost:{local_port}'
            return
    if not local_port:
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 0))
            local_port = sock.getsockname()[1]
    with (LOCAL / (service + '-forward.log')).open('w') as log:
        process = subprocess.Popen(['kubectl', '--context=freshmart', '-n', 'freshmart', 'port-forward', '--address=localhost',
                                    'service/' + service, f'{local_port}:{remote_port}'], stdout=log, stderr=log,
                                   creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        try:
            for _ in range(60):
                assert process.poll() is None, 'Port-forward exited; inspect local log'
                with socket.socket() as sock:
                    if sock.connect_ex(('127.0.0.1', local_port)) == 0:
                        break
                time.sleep(1)
            else:
                raise AssertionError('Port-forward did not start')
            yield f'http://localhost:{local_port}'
        finally:
            process.terminate()
            process.wait(timeout=15)


def snapshot():
    result = {}
    for table in ('categories', 'products', 'inventory', 'stock_movements', 'sales', 'sale_items', 'customers', 'app_users'):
        key = 'product_id' if table == 'inventory' else 'id'
        query = f"SELECT coalesce(jsonb_object_agg({key}, md5(row_to_json(t)::text)), '{{}}'::jsonb) FROM {table} t;"
        result[table] = json.loads(kube('exec', '-i', 'deployment/postgres', '--', 'psql', '-v', 'ON_ERROR_STOP=1',
                                      '-U', 'freshmart', '-d', 'freshmart_kubernetes_test', '-At', stdin=query))
    return result


def main():
    assert run(['git', '-C', str(ROOT.parent.parent), 'branch', '--show-current']) == 'main'
    nodes = json.loads(kube('get', 'nodes', '-o', 'json'))['items']
    assert len(nodes) == 1 and nodes[0]['metadata']['name'] == 'freshmart', 'Minikube only'
    config = json.loads(kube('get', 'configmap', 'freshmart-helm-config', '-o', 'json'))['data']
    assert config['DB_HOST'] == 'postgres' and config['DB_NAME'] == 'freshmart_kubernetes_test'
    assert config['FRONTEND_ORIGINS'] == 'http://localhost:3001'
    assert LOCAL.is_dir(), 'Run Install-Monitoring.ps1 first'
    for deployment in ('freshmart-helm-backend', 'freshmart-helm-frontend', 'freshmart-monitoring-prometheus',
                       'freshmart-monitoring-grafana', 'freshmart-monitoring-alertmanager', 'freshmart-monitoring-kube-state-metrics'):
        kube('rollout', 'status', 'deployment/' + deployment, '--timeout=240s')
    secret = json.loads(kube('get', 'secret', 'freshmart-monitoring-secrets', '-o', 'json'))['data']
    token = base64.b64decode(secret['MONITORING_TOKEN']).decode()
    login = json.loads((LOCAL / 'grafana-credentials.json').read_text(encoding='utf-8-sig'))
    auth = {'Authorization': 'Basic ' + base64.b64encode((login['username'] + ':' + login['password']).encode()).decode()}
    smoke_path = ROOT.parent / 'docker/smoke.py'
    spec = importlib.util.spec_from_file_location('smoke', smoke_path)
    smoke = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(smoke)
    before = snapshot()
    with contextlib.ExitStack() as stack:
        prom = stack.enter_context(forward('freshmart-monitoring-prometheus', 9090))
        grafana = stack.enter_context(forward('freshmart-monitoring-grafana', 3000))
        metrics = stack.enter_context(forward('freshmart-helm-metrics', 9091))
        backend = stack.enter_context(forward('freshmart-helm-backend', 8081))
        app = stack.enter_context(forward('freshmart-helm-frontend', 8080, 3001))

        def query(expr):
            result = fetch(prom + '/api/v1/query?' + urllib.parse.urlencode({'query': expr}))
            assert result['status'] == 'success'
            return result['data']['result']

        for _ in range(24):
            targets = fetch(prom + '/api/v1/targets')['data']['activeTargets']
            if len(targets) >= 4 and all(t['health'] == 'up' for t in targets):
                break
            time.sleep(5)
        else:
            raise AssertionError('Not all scrape targets are healthy')
        print('PASS: Application, kube-state-metrics, cAdvisor and Prometheus targets UP', flush=True)
        fetch(metrics + '/actuator/prometheus', expected=401, raw=True)
        fetch(metrics + '/actuator/prometheus', {'Authorization': 'Bearer wrong-token'}, expected=401, raw=True)
        fetch(backend + '/actuator/prometheus', {'Authorization': 'Bearer ' + token}, expected=401, raw=True)
        fetch(metrics + '/actuator/env', {'Authorization': 'Bearer ' + token}, expected=401, raw=True)
        print('PASS: Missing/wrong credentials, app-port scraping and sensitive Actuator endpoints denied', flush=True)
        count_expr = 'sum(http_server_requests_seconds_count{job="freshmart-backend",uri="/api/checkout",status="200"}) or vector(0)'
        initial_count = float(query(count_expr)[0]['value'][1])
        source_env = ROOT.parent / 'kubernetes/.local/.env'
        values = dict(line.split('=', 1) for line in source_env.read_text().splitlines() if line and not line.startswith('#'))
        assert values['DB_NAME'] == 'freshmart_kubernetes_test'
        values['FRONTEND_PORT'] = '3001'
        env_path = LOCAL / '.env'
        env_path.write_text('\n'.join(key + '=' + value for key, value in values.items()) + '\n')
        subprocess.run([sys.executable, str(smoke_path), '--env-file', str(env_path), '--state-file', str(LOCAL / 'checkout-state.json')], check=True)
        admin = smoke.Client(app)
        admin.login('admin@freshmart.com', values['BOOTSTRAP_ADMIN_PASSWORD'], 'ADMIN')
        for _ in range(20):
            admin.request('GET', '/api/products?q=private-monitoring-probe@example.test')
            admin.request('GET', '/api/pos/config')
        for _ in range(12):
            observed_count = float(query(count_expr)[0]['value'][1])
            if observed_count >= initial_count + 4:
                break
            time.sleep(5)
        else:
            raise AssertionError('Real checkout traffic did not appear in Prometheus')
        scrape = fetch(metrics + '/actuator/prometheus', {'Authorization': 'Bearer ' + token}, raw=True)
        fixture = json.loads((LOCAL / 'checkout-state.json').read_text())
        private = [token, login['password'], values['BOOTSTRAP_ADMIN_PASSWORD'], values['BOOTSTRAP_CASHIER_PASSWORD'],
                   'admin@freshmart.com', 'private-monitoring-probe@example.test', fixture['product'], *fixture['sales']]
        private.extend(cookie.value for cookie in admin.cookies)
        assert not any(value in scrape for value in private)
        print('PASS: Cash/card checkout and idempotency metrics; no fixture IDs, emails, cookies or credentials in scrape', flush=True)
        evidence = {}
        for metric in ('process_cpu_usage', 'jvm_memory_used_bytes', 'http_server_requests_seconds_bucket',
                       'kube_pod_status_ready', 'kube_pod_container_status_restarts_total',
                       'container_cpu_usage_seconds_total', 'container_memory_working_set_bytes'):
            result = query(metric)
            assert result, metric + ' has no real data'
            evidence[metric] = len(result)
        dashboard = fetch(grafana + '/api/dashboards/uid/freshmart-overview', auth)['dashboard']
        ds_health = fetch(grafana + '/api/datasources/uid/freshmart-prometheus/health', auth)
        assert ds_health['status'] == 'OK'
        panel_data = {}
        for panel in dashboard['panels']:
            if panel['type'] == 'row':
                continue
            expr = panel['targets'][0]['expr'].replace('$namespace', 'freshmart')
            # Query through Grafana's actual provisioned proxy, not only Prometheus.
            data = fetch(grafana + '/api/datasources/proxy/uid/freshmart-prometheus/api/v1/query?'
                         + urllib.parse.urlencode({'query': expr}), auth)
            assert data['status'] == 'success', panel['title']
            result = data['data']['result']
            panel_data[panel['title']] = len(result)
            if panel['title'] != 'Alert state history':
                assert result, panel['title'] + ' has no data'
                assert all(sample['value'][1] not in ('NaN', '+Inf', '-Inf') for sample in result), panel['title'] + ' is not finite'
        print(f'PASS: Grafana datasource and {len(panel_data)} dashboard queries return actual metrics', flush=True)
        after = snapshot()
        for table, rows in before.items():
            assert all(after[table].get(key) == digest for key, digest in rows.items()), 'Existing rows changed in ' + table
        print('PASS: Existing records in eight business tables unchanged; only new test fixtures added', flush=True)
        (LOCAL / 'live-results.json').write_text(json.dumps({'targets': [{ 'job': t['labels']['job'], 'health': t['health']} for t in targets],
            'metricSeries': evidence, 'dashboardPanels': panel_data, 'checkoutRequestIncrease': observed_count - initial_count,
            'preservedRows': {table: len(rows) for table, rows in before.items()}}, indent=2) + '\n')


if __name__ == '__main__':
    main()
