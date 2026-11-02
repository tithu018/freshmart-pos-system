"""Offline monitoring contracts. Requires Helm and PyYAML (existing Helm test requirements)."""
import json
import pathlib
import subprocess
import unittest
import yaml

ROOT = pathlib.Path(__file__).resolve().parent


def render(chart, *args):
    output = subprocess.run(['helm', 'template', 'freshmart-monitoring', str(chart), '-n', 'freshmart', *args],
                            capture_output=True, text=True, check=True).stdout
    return [item for item in yaml.safe_load_all(output) if item]


class MonitoringChartTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.objects = render(ROOT / 'chart')

    def test_no_public_services_or_embedded_credentials(self):
        self.assertFalse({'Secret', 'Ingress'} & {o['kind'] for o in self.objects})
        for obj in self.objects:
            if obj['kind'] == 'Service':
                self.assertEqual(obj['spec']['type'], 'ClusterIP')
            if obj['kind'] == 'Deployment':
                pod = obj['spec']['template']['spec']
                self.assertTrue(pod['securityContext']['runAsNonRoot'])
                for c in pod['containers']:
                    self.assertFalse(c['securityContext']['allowPrivilegeEscalation'])
                    self.assertTrue(c['securityContext']['readOnlyRootFilesystem'])
                    self.assertEqual(c['securityContext']['capabilities']['drop'], ['ALL'])
                    self.assertIn('limits', c['resources'])

    def test_discovery_and_kubernetes_tls(self):
        cm = next(o for o in self.objects if o['metadata']['name'].endswith('-prometheus') and o['kind'] == 'ConfigMap')
        config = yaml.safe_load(cm['data']['prometheus.yml'])
        jobs = {j['job_name']: j for j in config['scrape_configs']}
        app = jobs['freshmart-backend']
        self.assertEqual(app['metrics_path'], '/actuator/prometheus')
        self.assertEqual(app['kubernetes_sd_configs'][0]['role'], 'pod')
        self.assertIn('credentials_file', app['authorization'])
        cadvisor = jobs['kubernetes-cadvisor']
        self.assertEqual(cadvisor['scheme'], 'https')
        self.assertNotIn('insecure_skip_verify', cadvisor['tls_config'])
        self.assertEqual(cadvisor['metric_relabel_configs'][0]['regex'], 'freshmart')
        self.assertTrue(any(r['action'] == 'labelkeep' for r in cadvisor['metric_relabel_configs']))

    def test_rbac_cannot_read_secrets_or_mutate_cluster(self):
        for obj in self.objects:
            if obj['kind'] in ('Role', 'ClusterRole'):
                for rule in obj['rules']:
                    self.assertFalse({'secrets', '*'} & set(rule['resources']))
                    self.assertTrue(set(rule['verbs']) <= {'get', 'list', 'watch'})
        ksm = next(o for o in self.objects if o['kind'] == 'Role' and o['metadata']['name'].endswith('-kube-state-metrics'))
        self.assertEqual({r for rule in ksm['rules'] for r in rule['resources']}, {'pods', 'deployments'})

    def test_dashboard_has_real_queries_and_provisioned_datasource(self):
        cm = next(o for o in self.objects if o['kind'] == 'ConfigMap' and o['metadata']['name'].endswith('-dashboard'))
        dashboard = json.loads(cm['data']['freshmart.json'])
        self.assertEqual(dashboard['uid'], 'freshmart-overview')
        panels = [p for p in dashboard['panels'] if p['type'] != 'row']
        self.assertGreaterEqual(len(panels), 20)
        self.assertTrue(all(p['datasource']['uid'] == 'freshmart-prometheus' for p in panels))
        queries = ' '.join(t['expr'] for p in panels for t in p['targets'])
        for metric in ('http_server_requests_seconds_bucket', 'jvm_memory_used_bytes', 'container_cpu_usage_seconds_total',
                       'kube_pod_status_ready', 'kube_pod_container_status_restarts_total', 'ALERTS'):
            self.assertIn(metric, queries)
        self.assertNotIn('testdata', json.dumps(dashboard))
        # Enabling both instant and range returns two frames and duplicates stat cards.
        for panel in panels:
            if panel['type'] == 'stat':
                self.assertTrue(all(not (t.get('instant') and t.get('range')) for t in panel['targets']))

    def test_test_alert_is_opt_in_and_persistent_data_survives_uninstall(self):
        rules = next(o for o in self.objects if o['kind'] == 'ConfigMap' and o['metadata']['name'].endswith('-rules'))
        self.assertNotIn('smoke.yml', rules['data'])
        enabled = render(ROOT / 'chart', '--set', 'testAlert=true')
        rules = next(o for o in enabled if o['kind'] == 'ConfigMap' and o['metadata']['name'].endswith('-rules'))
        self.assertIn('smoke.yml', rules['data'])
        pvcs = [o for o in self.objects if o['kind'] == 'PersistentVolumeClaim']
        self.assertEqual(len(pvcs), 3)
        self.assertTrue(all(p['metadata']['annotations']['helm.sh/resource-policy'] == 'keep' for p in pvcs))

    def test_app_metrics_are_opt_in_and_not_on_the_application_service(self):
        app = render(ROOT.parent / 'helm', '-f', str(ROOT / 'app-values.yaml'))
        backend = next(o for o in app if o['kind'] == 'Deployment' and o['metadata']['name'].endswith('-backend'))
        container = backend['spec']['template']['spec']['containers'][0]
        token = next(e for e in container['env'] if e['name'] == 'MONITORING_TOKEN')
        self.assertIn('secretKeyRef', token['valueFrom'])
        self.assertIn({'name': 'metrics', 'containerPort': 9091}, container['ports'])
        service = next(o for o in app if o['kind'] == 'Service' and o['metadata']['name'].endswith('-backend'))
        self.assertEqual([p['port'] for p in service['spec']['ports']], [8081])
        self.assertTrue(any(o['kind'] == 'NetworkPolicy' for o in app))


if __name__ == '__main__':
    unittest.main(verbosity=2)
