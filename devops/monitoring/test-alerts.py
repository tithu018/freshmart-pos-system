"""Opt-in synthetic alert through Prometheus -> Alertmanager, with automatic cleanup.

Only monitoring pods restart; the POS, database, limits and replica counts are unchanged.
"""
import importlib.util
import json
import pathlib
import sys
import time

sys.dont_write_bytecode = True
ROOT = pathlib.Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('live', ROOT / 'test-live.py')
live = importlib.util.module_from_spec(spec)
spec.loader.exec_module(live)


def set_test(enabled):
    live.run(['helm', 'upgrade', 'freshmart-monitoring', str(ROOT / 'chart'), '--kube-context', 'freshmart', '-n', 'freshmart',
              '--reuse-values', '--set', 'testAlert=' + str(enabled).lower(), '--wait', '--rollback-on-failure', '--timeout', '5m', '--history-max', '10'])


def main():
    assert live.run(['git', '-C', str(ROOT.parent.parent), 'branch', '--show-current']) == 'main'
    nodes = json.loads(live.kube('get', 'nodes', '-o', 'json'))['items']
    assert len(nodes) == 1 and nodes[0]['metadata']['name'] == 'freshmart', 'Minikube only'
    values = json.loads(live.run(['helm', 'get', 'values', 'freshmart-monitoring', '--kube-context', 'freshmart', '-n', 'freshmart', '-a', '-o', 'json']))
    assert not values['testAlert'], 'An existing test alert is already enabled; do not overwrite it'
    print('Enabling the safe synthetic test; POS traffic is unaffected.', flush=True)
    try:
        set_test(True)
        with live.forward('freshmart-monitoring-prometheus', 9090) as prom, live.forward('freshmart-monitoring-alertmanager', 9093) as am:
            for _ in range(30):
                firing = live.fetch(prom + '/api/v1/alerts')['data']['alerts']
                received = live.fetch(am + '/api/v2/alerts')
                if any(a['labels']['alertname'] == 'FreshMartMonitoringTest' and a['state'] == 'firing' for a in firing) and any(
                        a['labels']['alertname'] == 'FreshMartMonitoringTest' for a in received):
                    print('PASS: Synthetic alert fired in Prometheus and reached Alertmanager', flush=True)
                    break
                time.sleep(5)
            else:
                raise AssertionError('Synthetic alert did not reach Alertmanager')
    finally:
        print('Removing the synthetic rule and restoring normal monitoring.', flush=True)
        set_test(False)
    with live.forward('freshmart-monitoring-prometheus', 9090) as prom, live.forward('freshmart-monitoring-alertmanager', 9093) as am:
        assert not any(a['labels']['alertname'] == 'FreshMartMonitoringTest' for a in live.fetch(prom + '/api/v1/alerts')['data']['alerts'])
        # Removed rules resolve after their validity window; allow Alertmanager to expire it.
        for _ in range(72):
            if not any(a['labels']['alertname'] == 'FreshMartMonitoringTest' for a in live.fetch(am + '/api/v2/alerts')):
                break
            time.sleep(5)
        else:
            raise AssertionError('Synthetic alert has not resolved in Alertmanager')
    print('PASS: Synthetic alert removed/resolved; normal monitoring restored', flush=True)
    (ROOT / '.local/alert-results.json').write_text(json.dumps({'syntheticFired': True, 'receivedByAlertmanager': True,
                                                            'resolved': True, 'posFaultsInjected': False}, indent=2) + '\n')


if __name__ == '__main__':
    main()
