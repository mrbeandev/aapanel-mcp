# Changelog

## 1.2.0

Added
- `node` domain: aaPanel Node.js projects (served by `/v2/project/nodejs/*`). Read tier:
  `node_project_list`, `node_project_info`, `node_project_status` (run state + CPU/memory),
  `node_project_ports`, `node_project_domains`, `node_project_logs`. Write tier only:
  `node_project_control` (start / stop / restart). Node projects live in the `sites` table
  with `project_type='Node'`, so the website list never showed them.
- `site_list` now says in its description and its output that Node.js projects are listed
  separately by `node_project_list`.

Fixed
- Docker tools failed on aaPanel 8.x with "module not found". The bare `/btdocker/...` path
  is caught by the panel's plugin loader, which answers with HTTP 200, so the client's
  404-driven `/v2` fallback never fired. Docker calls now go to `/v2/btdocker/...` directly.
- v2 responses (`{status: 0|-1, message: ...}`) are unwrapped: `status: -1` is now a failure
  (only `status: false` was before), and data is read from `message`
  (e.g. `message.container_list`, `message.images_list`).
- `docker_image_pull` sends `image` (what the panel reads) instead of `name`, and uses the
  synchronous `pull_high_api`; container logs send `tail` instead of `line`.

Tests
- 19 new tests (`tests/test_node_docker.py`) against the fake panel, replaying the v2
  response shapes of aaPanel 8.0.8. Full suite: 218 tests, all passing.

## 1.1.0

- Security review: IP allowlist hole fixed (branch `security-review`).
