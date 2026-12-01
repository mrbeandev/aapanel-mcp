# coding: utf-8
"""v1.2.0: Node.js project tools and the Docker manager on aaPanel 8 (/v2 controllers).

The fake panel answers the way aaPanel 8.0.8's v2 controllers do: `public.return_message`
gives `{status: 0|-1, timestamp, message: <data>}`, a plain string becomes
`{message: {result: "..."}}`.
"""

import os
import unittest

from support import FakePanel, basic_routes
from mcpd.panel_client import PanelClient
from mcpd.registry import TIER_WRITE, ToolContext, ToolError, validate
from mcpd.tools import build_registry


def v2(data, status=0):
    if isinstance(data, str):
        data = {'result': data}
    return {'status': status, 'timestamp': 1764500000, 'message': data}


NODE = '/v2/project/nodejs/'
PROJECT = {
    'id': 7, 'name': 'postrender', 'path': '/www/wwwroot/postrender', 'status': '1',
    'ps': 'PostRender', 'project_type': 'Node', 'run': True, 'listen': [3000],
    'listen_ok': True, 'ssl': -1,
    'project_config': {'project_script': 'npm run start', 'port': 3000,
                       'nodejs_version': 'v20.11.0', 'run_user': 'www',
                       'domains': ['postrender.top']},
    'load_info': {}, 'addtime': '2026-11-01 10:00:00',
}


class Base(unittest.TestCase):
    def setUp(self):
        self.panel_fake = FakePanel()
        basic_routes(self.panel_fake)
        self.registry = build_registry()
        self.client = PanelClient(timeout=5)
        self.ctx = ToolContext(self.client, {}, self.registry)

    def tearDown(self):
        self.panel_fake.stop()

    def call(self, name, arguments=None):
        tool = self.registry.get(name)
        self.assertIsNotNone(tool, 'no such tool: %s' % name)
        return tool.handler(self.ctx, validate(tool.input_schema, arguments or {}))

    def paths(self):
        return [c['path'] for c in self.panel_fake.calls]


class NodeProjectTest(Base):
    def test_list_reads_the_node_controller_and_trims_rows(self):
        self.panel_fake.route(NODE + 'get_project_list', None,
                              v2({'data': [PROJECT], 'page': ''}))
        out = self.call('node_project_list')
        self.assertIn(NODE + 'get_project_list', self.paths())
        text = repr(out)
        self.assertIn('postrender', text)
        self.assertIn('3000', text)

    def test_list_passes_search_and_paging(self):
        self.panel_fake.route(NODE + 'get_project_list', None, v2({'data': [], 'page': ''}))
        self.call('node_project_list', {'search': 'post', 'page': 2, 'limit': 5})
        params = self.panel_fake.calls[-1]['params']
        self.assertEqual(params.get('search'), 'post')
        self.assertEqual(str(params.get('p')), '2')
        self.assertEqual(str(params.get('limit')), '5')

    def test_info_sends_project_name(self):
        self.panel_fake.route(NODE + 'get_project_info', None, v2(PROJECT))
        out = self.call('node_project_info', {'project': 'postrender'})
        self.assertEqual(self.panel_fake.calls[-1]['params'].get('project_name'), 'postrender')
        self.assertIn('npm run start', repr(out))

    def test_ports_come_from_listen_and_config(self):
        self.panel_fake.route(NODE + 'get_project_info', None, v2(PROJECT))
        out = self.call('node_project_ports', {'project': 'postrender'})
        self.assertIn(3000, out['ports'])

    def test_status_reports_running(self):
        self.panel_fake.route(NODE + 'get_project_run_state', None, v2(True))
        self.panel_fake.route(NODE + 'get_project_load_info', None, v2({'cpu_percent': 1.5}))
        out = self.call('node_project_status', {'project': 'postrender'})
        self.assertIn('True', repr(out))
        self.assertIn(NODE + 'get_project_run_state', self.paths())

    def test_domains(self):
        self.panel_fake.route(NODE + 'project_get_domain', None,
                              v2([{'name': 'postrender.top', 'port': 80}]))
        out = self.call('node_project_domains', {'project': 'postrender'})
        self.assertIn('postrender.top', repr(out))

    def test_logs_are_tailed(self):
        log = '\n'.join('line %d' % i for i in range(500))
        self.panel_fake.route(NODE + 'get_project_log', None, v2(log))
        out = self.call('node_project_logs', {'project': 'postrender', 'lines': 10})
        text = repr(out)
        self.assertIn('line 499', text)
        self.assertNotIn('line 100\\n', text)

    def test_unknown_project_is_a_readable_error(self):
        self.panel_fake.route(NODE + 'get_project_info', None,
                              v2('The project does not exist', status=-1))
        with self.assertRaises(ToolError) as caught:
            self.call('node_project_info', {'project': 'nope'})
        self.assertIn('does not exist', caught.exception.message)

    def test_control_calls_the_matching_method(self):
        for action in ('start', 'stop', 'restart'):
            self.panel_fake.route(NODE + '%s_project' % action, None, v2('ok'))
            out = self.call('node_project_control', {'project': 'postrender', 'action': action})
            self.assertEqual(self.paths()[-1], NODE + '%s_project' % action)
            self.assertEqual(self.panel_fake.calls[-1]['params'].get('project_name'), 'postrender')
            self.assertEqual(out['status'], 'ok')

    def test_control_failure_raises(self):
        self.panel_fake.route(NODE + 'start_project', None, v2('Start failed', status=-1))
        with self.assertRaises(ToolError):
            self.call('node_project_control', {'project': 'postrender', 'action': 'start'})

    def test_control_is_write_tier_and_reads_are_read_tier(self):
        self.assertEqual(self.registry.get('node_project_control').tier, TIER_WRITE)
        for name in ('node_project_list', 'node_project_info', 'node_project_status',
                     'node_project_ports', 'node_project_domains', 'node_project_logs'):
            self.assertNotEqual(self.registry.get(name).tier, TIER_WRITE, name)

    def test_control_rejects_other_actions(self):
        tool = self.registry.get('node_project_control')
        with self.assertRaises(Exception):
            validate(tool.input_schema, {'project': 'x', 'action': 'delete'})


class SiteListNoteTest(Base):
    def test_site_list_points_at_node_tool(self):
        out = self.call('site_list')
        self.assertIn('node_project_list', repr(out))


class DockerV2Test(Base):
    def setUp(self):
        super().setUp()
        os.makedirs(os.path.join(self.panel_fake.panel_home, 'class_v2', 'btdockerModelV2'),
                    exist_ok=True)

    def test_containers_go_straight_to_v2_and_unwrap_container_list(self):
        self.panel_fake.route('/v2/btdocker/container/get_list', None, v2({
            'online_cpus': 2, 'grouped_by_status': {},
            'container_list': [{'id': 'abc', 'name': 'redis', 'status': 'running'}]}))
        out = self.call('docker_containers')
        self.assertEqual(self.paths()[-1], '/v2/btdocker/container/get_list')
        self.assertNotIn('/btdocker/container/get_list', self.paths())
        self.assertEqual(out['containers'][0]['name'], 'redis')

    def test_status_minus_one_is_a_failure(self):
        self.panel_fake.route('/v2/btdocker/container/get_list', None,
                              v2('docker connection failed', status=-1))
        with self.assertRaises(ToolError) as caught:
            self.call('docker_containers')
        self.assertIn('docker connection failed', caught.exception.message)

    def test_images_unwrap_images_list(self):
        self.panel_fake.route('/v2/btdocker/image/image_list', None, v2({
            'images_list': [{'id': 'sha256:1', 'name': 'nginx:latest'}]}))
        out = self.call('docker_images')
        self.assertEqual(out['images'][0]['name'], 'nginx:latest')

    def test_networks_and_volumes_accept_plain_lists(self):
        self.panel_fake.route('/v2/btdocker/network/get_host_network', None,
                              v2([{'name': 'bridge'}]))
        self.panel_fake.route('/v2/btdocker/volume/get_volume_list', None,
                              v2([{'Name': 'data'}]))
        self.assertEqual(self.call('docker_networks')['networks'][0]['name'], 'bridge')
        self.assertEqual(self.call('docker_volumes')['volumes'][0]['Name'], 'data')

    def test_image_pull_sends_image_not_name(self):
        self.panel_fake.route('/v2/btdocker/image/pull_high_api', None,
                              v2('The image was pulled successfully.'))
        self.panel_fake.route('/v2/btdocker/image/pull', None,
                              v2('The image was pulled successfully.'))
        self.call('docker_image_pull', {'image': 'nginx:1.27'})
        params = self.panel_fake.calls[-1]['params']
        self.assertEqual(params.get('image'), 'nginx:1.27')
        self.assertNotIn('name', params)

    def test_container_logs_send_tail(self):
        self.panel_fake.route('/v2/btdocker/container/get_logs', None, v2('hello'))
        self.call('docker_container_logs', {'container': 'abc', 'lines': '50'})
        params = self.panel_fake.calls[-1]['params']
        self.assertEqual(params.get('id'), 'abc')
        self.assertEqual(str(params.get('tail')), '50')


if __name__ == '__main__':
    unittest.main()
