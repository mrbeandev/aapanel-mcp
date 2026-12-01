# coding: utf-8
"""Node.js projects: the panel's Node project manager at /v2/project/nodejs/<method>.

aaPanel keeps Node.js projects in the same `sites` table as websites, but with
`project_type='Node'`, and manages them through its own controller. The plain website
listing never shows them, so these tools are the only way to see a Node app.
"""

from ..registry import TIER_READ, TIER_WRITE
from .common import PAGE_ARGS, ToolError, integer, obj, ok, rows_of, string, v2_payload

DOMAIN = 'node'

PROJECT_ARG = string('Node project name, exactly as node_project_list shows it.', minLength=1)

# The fields of project_config worth showing a model; the rest is panel bookkeeping.
CONFIG_FIELDS = ('project_script', 'project_cwd', 'port', 'nodejs_version', 'run_user',
                 'is_power_on', 'max_memory_limit', 'domains', 'pm2_name', 'project_type',
                 'bind_extranet')
ROW_FIELDS = ('id', 'name', 'path', 'status', 'ps', 'addtime', 'run', 'listen', 'listen_ok',
              'ssl', 'load_info')


def _call(panel, method, what, **params):
    result = panel.request('/v2/project/nodejs/%s' % method, params, allow_v2_fallback=False)
    return v2_payload(result, what)


def _trim(row):
    if not isinstance(row, dict):
        return row
    out = {field: row[field] for field in ROW_FIELDS if field in row}
    config = row.get('project_config')
    if isinstance(config, dict):
        out['config'] = {field: config[field] for field in CONFIG_FIELDS if field in config}
    return out


def _ports(info):
    ports = set()
    for port in (info.get('listen') or []) if isinstance(info, dict) else []:
        try:
            ports.add(int(port))
        except (TypeError, ValueError):
            pass
    config = info.get('project_config') if isinstance(info, dict) else None
    if isinstance(config, dict) and str(config.get('port') or '').strip().isdigit():
        ports.add(int(config['port']))
    return sorted(ports)


def _project(panel, name):
    info = _call(panel, 'get_project_info', 'Reading Node project %s' % name, project_name=name)
    if not isinstance(info, dict) or not info:
        raise ToolError('No Node project named %r. Call node_project_list to see the names.' % name)
    return info


def register(registry):
    tool = registry.tool

    @tool('node_project_list',
          'List the Node.js projects on this server (apps run by the panel\'s Node project '
          'manager), with run state, listening ports and load. Websites are listed separately '
          'by site_list.',
          TIER_READ, schema=obj(dict(PAGE_ARGS)), domain=DOMAIN, title='List Node projects')
    def node_project_list(ctx, args):
        result = _call(ctx.panel, 'get_project_list', 'Listing Node projects',
                       search=args.get('search', ''), p=args.get('page', 1),
                       limit=args.get('limit', 100))
        rows = rows_of(result)
        payload = {'projects': [_trim(r) for r in rows], 'count': len(rows)}
        if isinstance(result, dict) and result.get('page'):
            payload['pagination'] = result['page']
        return payload

    @tool('node_project_info',
          'Everything about one Node.js project: script, working directory, Node version, '
          'run user, configured port and the ports it is actually listening on.',
          TIER_READ, schema=obj({'project': PROJECT_ARG}, required=['project']),
          domain=DOMAIN, title='Node project info')
    def node_project_info(ctx, args):
        info = _project(ctx.panel, args['project'])
        trimmed = _trim(info)
        trimmed['ports'] = _ports(info)
        return trimmed

    @tool('node_project_status',
          'Whether a Node.js project is running, with its process load (CPU, memory, PIDs).',
          TIER_READ, schema=obj({'project': PROJECT_ARG}, required=['project']),
          domain=DOMAIN, title='Node project status')
    def node_project_status(ctx, args):
        name = args['project']
        running = _call(ctx.panel, 'get_project_run_state', 'Reading run state of %s' % name,
                        project_name=name)
        load = _call(ctx.panel, 'get_project_load_info', 'Reading load of %s' % name,
                     project_name=name)
        return {'project': name, 'running': bool(running), 'load': load}

    @tool('node_project_ports',
          'The ports a Node.js project is configured for and listening on.',
          TIER_READ, schema=obj({'project': PROJECT_ARG}, required=['project']),
          domain=DOMAIN, title='Node project ports')
    def node_project_ports(ctx, args):
        info = _project(ctx.panel, args['project'])
        config = info.get('project_config') if isinstance(info.get('project_config'), dict) else {}
        return {'project': args['project'], 'configured_port': config.get('port'),
                'listening': info.get('listen') or [], 'listen_ok': info.get('listen_ok'),
                'ports': _ports(info)}

    @tool('node_project_domains',
          'The domains bound to a Node.js project (the panel proxies them to the app).',
          TIER_READ, schema=obj({'project': PROJECT_ARG}, required=['project']),
          domain=DOMAIN, title='Node project domains')
    def node_project_domains(ctx, args):
        result = _call(ctx.panel, 'project_get_domain', 'Reading domains of %s' % args['project'],
                       project_name=args['project'])
        return {'project': args['project'], 'domains': rows_of(result) or result}

    @tool('node_project_logs',
          'The run log of a Node.js project (its stdout/stderr as the panel keeps it).',
          TIER_READ, schema=obj({
              'project': PROJECT_ARG,
              'lines': integer('Return only the last N lines.', default=200, minimum=1,
                               maximum=5000),
          }, required=['project']), domain=DOMAIN, title='Node project logs')
    def node_project_logs(ctx, args):
        result = _call(ctx.panel, 'get_project_log', 'Reading log of %s' % args['project'],
                       project_name=args['project'])
        text = result if isinstance(result, str) else (
            result.get('data') if isinstance(result, dict) and isinstance(result.get('data'), str)
            else result)
        if isinstance(text, str):
            text = '\n'.join(text.splitlines()[-int(args.get('lines', 200)):])
        return {'project': args['project'], 'log': text}

    @tool('node_project_control',
          'Start, stop or restart a Node.js project.',
          TIER_WRITE, schema=obj({
              'project': PROJECT_ARG,
              'action': string('What to do.', enum=['start', 'stop', 'restart']),
          }, required=['project', 'action']), domain=DOMAIN, title='Start/stop Node project',
          annotations={'destructiveHint': False, 'idempotentHint': True})
    def node_project_control(ctx, args):
        name, action = args['project'], args['action']
        result = _call(ctx.panel, '%s_project' % action, '%s of Node project %s' % (
            action.capitalize(), name), project_name=name)
        return ok('Node project %s: %s.' % (name, action), panel_result=result)
