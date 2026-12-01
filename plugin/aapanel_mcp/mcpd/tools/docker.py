# coding: utf-8
"""Docker tools: the panel's Docker manager at /v2/btdocker/<module>/<method>."""

import os

from ..config import panel_home
from ..registry import TIER_DESTRUCTIVE, TIER_RAW, TIER_READ, TIER_WRITE
from .common import NO_ARGS, expect, obj, ok, rows_of, string, v2_payload

DOMAIN = 'docker'

MODULES = ('container', 'image', 'compose', 'network', 'volume', 'project', 'registry',
           'status', 'app', 'backup', 'dkgroup', 'proxy', 'setup', 'site')


def _docker_available(panel):
    return os.path.exists(os.path.join(panel_home(), 'class_v2', 'btdockerModelV2'))


DOCKER_SOCKET = 'unix:///var/run/docker.sock'

def _call(panel, module, method, **params):
    # aaPanel 8 serves the Docker manager only under /v2. The bare /btdocker/... path is
    # caught by the plugin loader, which answers "module not found" with HTTP 200, so the
    # client's 404-driven /v2 fallback never fires. Go to /v2 directly.
    return panel.request('/v2/btdocker/%s/%s' % (module, method), params,
                         allow_v2_fallback=False)

def _data(panel, module, method, what, **params):
    """Call a Docker method and unwrap the v2 `{status: 0, message: <data>}` envelope."""
    return v2_payload(_call(panel, module, method, **params), what)

def _listing(data, *keys):
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        for key in keys:
            if isinstance(data.get(key), list):
                return data[key]
    return rows_of(data)


def register(registry):
    tool = registry.tool
    available = _docker_available

    @tool('docker_containers', 'List Docker containers with their state, image and ports.',
          TIER_READ, schema=NO_ARGS, domain=DOMAIN, title='List containers', available=available)
    def docker_containers(ctx, args):
        data = _data(ctx.panel, 'container', 'get_list', 'Listing containers', p=1, limit=200)
        return {'containers': _listing(data, 'container_list')}

    @tool('docker_container_info', 'Full inspection of one container.', TIER_READ,
          schema=obj({'container': string('Container id or name.')}, required=['container']),
          domain=DOMAIN, title='Container details', available=available)
    def docker_container_info(ctx, args):
        return _data(ctx.panel, 'container', 'get_container_info', 'Inspecting the container',
                     id=args['container'])

    @tool('docker_container_logs', 'Recent log output from a container.', TIER_READ,
          schema=obj({
              'container': string('Container id or name.'),
              'lines': string('How many lines to return.', default='200'),
          }, required=['container']), domain=DOMAIN, title='Container logs', available=available)
    def docker_container_logs(ctx, args):
        logs = _data(ctx.panel, 'container', 'get_logs', 'Reading the container logs',
                     id=args['container'], tail=args['lines'])
        return {'container': args['container'], 'logs': logs}

    @tool('docker_images', 'List Docker images on this host.', TIER_READ, schema=NO_ARGS,
          domain=DOMAIN, title='List images', available=available)
    def docker_images(ctx, args):
        result = _data(ctx.panel, 'image', 'image_list', 'Listing images', p=1, limit=200)
        return {'images': _listing(result, 'images_list')}

    @tool('docker_networks', 'List Docker networks.', TIER_READ, schema=NO_ARGS,
          domain=DOMAIN, title='List networks', available=available)
    def docker_networks(ctx, args):
        result = _data(ctx.panel, 'network', 'get_host_network', 'Listing networks')
        return {'networks': _listing(result)}

    @tool('docker_volumes', 'List Docker volumes.', TIER_READ, schema=NO_ARGS,
          domain=DOMAIN, title='List volumes', available=available)
    def docker_volumes(ctx, args):
        result = _data(ctx.panel, 'volume', 'get_volume_list', 'Listing volumes', p=1, limit=200)
        return {'volumes': _listing(result)}

    @tool('docker_system_info', 'Docker daemon version, storage driver and resource usage.',
          TIER_READ, schema=NO_ARGS, domain=DOMAIN, title='Docker system info',
          available=available)
    def docker_system_info(ctx, args):
        return _data(ctx.panel, 'status', 'get_docker_system_info', 'Reading Docker system info')

    @tool('docker_container_control', 'Start, stop, restart, pause or unpause a container.',
          TIER_WRITE, schema=obj({
              'container': string('Container id or name.'),
              'action': string('What to do.',
                               enum=['start', 'stop', 'restart', 'pause', 'unpause', 'reload']),
          }, required=['container', 'action']), domain=DOMAIN, title='Control container',
          available=available)
    def docker_container_control(ctx, args):
        result = expect(_call(ctx.panel, 'container', args['action'], id=args['container']),
                        '%sing the container' % args['action'].title())
        return ok('Container %s: %s.' % (args['container'], args['action']), panel_result=result)

    @tool('docker_image_pull', 'Pull an image from a registry.', TIER_WRITE,
          schema=obj({
              'image': string('Image name with tag, e.g. nginx:latest.'),
          }, required=['image']), domain=DOMAIN, title='Pull image', available=available)
    def docker_image_pull(ctx, args):
        result = expect(_call(ctx.panel, 'image', 'pull_high_api', image=args['image'],
                              registry='docker.io', url=DOCKER_SOCKET, username='', password=''),
                        'Pulling the image')
        return ok('Pulled %s.' % args['image'], panel_result=result)

    @tool('docker_container_delete', 'Remove a container. Anything not on a volume is lost.',
          TIER_DESTRUCTIVE, schema=obj({
              'container': string('Container id or name.'),
          }, required=['container']), domain=DOMAIN, title='Delete container',
          available=available)
    def docker_container_delete(ctx, args):
        result = expect(_call(ctx.panel, 'container', 'del_container', id=args['container']),
                        'Deleting the container')
        return ok('Container %s removed.' % args['container'], panel_result=result)

    @tool('docker_image_delete', 'Remove an image from this host.', TIER_DESTRUCTIVE,
          schema=obj({'image': string('Image id or name.')}, required=['image']),
          domain=DOMAIN, title='Delete image', available=available)
    def docker_image_delete(ctx, args):
        result = expect(_call(ctx.panel, 'image', 'remove', id=args['image'], name=args['image'], force=0),
                        'Removing the image')
        return ok('Image %s removed.' % args['image'], panel_result=result)

    @tool('docker_call',
          'Call any method of the panel Docker manager, for anything the tools above do not '
          'cover: compose projects, registries, backups. The module is one of %s.'
          % ', '.join(MODULES),
          TIER_RAW, schema=obj({
              'module': string('Docker manager module.', enum=list(MODULES)),
              'method': string('Method name, e.g. get_list, create_async, prune.'),
              'params': {'type': 'object', 'description': 'Parameters for the method.',
                         'default': {}},
          }, required=['module', 'method']), domain=DOMAIN, title='Raw Docker call',
          available=available)
    def docker_call(ctx, args):
        params = args.get('params') or {}
        return {'module': args['module'], 'method': args['method'],
                'result': _call(ctx.panel, args['module'], args['method'], **params)}
