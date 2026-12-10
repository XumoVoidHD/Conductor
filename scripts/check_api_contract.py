"""Export OpenAPI and check REST models, tags and Bruno request coverage.

Run with PYTHONPATH=backend:. python scripts/check_api_contract.py [output.json]
No application startup, database connection, or broker is needed.
"""
import json
from pathlib import Path
import re
import sys

from app.main import app


def check():
    schema = app.openapi()
    paths = schema['paths']
    # Explicit public contracts: changing a response schema or tag needs review here.
    expected = {
        ('/api/v1/auth/register', 'post'): ('201', 'UserResponse', 'auth'),
        ('/api/v1/auth/login', 'post'): ('200', 'TokenResponse', 'auth'),
        ('/api/v1/auth/me', 'get'): ('200', 'UserResponse', 'auth'),
        ('/api/v1/auth/ws-ticket', 'post'): ('201', 'WsTicketResponse', 'auth'),
        ('/api/v1/nodes', 'post'): ('201', 'NodeDeployResponse', 'nodes'),
        ('/api/v1/nodes', 'get'): ('200', 'NodeListResponse', 'nodes'),
        ('/api/v1/nodes/kill-switch', 'post'): ('200', 'KillSwitchResponse', 'nodes'),
        ('/api/v1/overview', 'get'): ('200', 'AccountOverviewResponse', 'observe'),
        ('/api/v1/nodes/{node_id}', 'get'): ('200', 'NodeResponse', 'nodes'),
        ('/api/v1/nodes/{node_id}/resources', 'get'): ('200', 'NodeResourcesResponse', 'nodes'),
        ('/api/v1/nodes/{node_id}/resources', 'patch'): ('200', 'NodeResourcesResponse', 'nodes'),
        ('/api/v1/nodes/{node_id}/snapshot', 'get'): ('200', 'NodeSnapshotResponse', 'nodes'),
        ('/api/v1/strategies', 'get'): ('200', 'StrategyListResponse', 'strategies'),
        ('/api/v1/strategies', 'post'): ('201', 'StrategyResponse', 'strategies'),
        ('/api/v1/strategies/{slug}/access', 'post'): ('201', 'StrategyGrantAccessResponse', 'strategies'),
    }
    for action in ('run', 'stop', 'restart', 'halt', 'reset'):
        expected[(f'/api/v1/nodes/{{node_id}}/{action}', 'post')] = ('200', 'NodeActionResponse', 'nodes')
    expected[('/api/v1/nodes/{node_id}', 'delete')] = ('200', 'NodeActionResponse', 'nodes')
    for (path, method), (status, model, tag) in expected.items():
        operation = paths[path][method]
        assert tag in operation['tags'], (path, 'tag')
        response = operation['responses'][status]['content']['application/json']['schema']
        assert response['$ref'] == f'#/components/schemas/{model}', (path, response)
    def canonical(path):
        return re.sub(r'\{[^{}]+\}', '{}', path)
    documented = set()
    for file in Path('backend/bruno').rglob('*.bru'):
        source = file.read_text()
        match = re.search(r'(?m)^(get|post|delete|put|patch) \{\s+url: \{\{baseUrl\}\}([^\s?]+)', source)
        if not match:
            continue
        method, path = match.groups()
        path = re.sub(r'\{\{\w+\}\}', '{}', path)
        candidates = [p for p in paths if canonical(p) == path]
        assert any(method in paths[p] for p in candidates), (str(file), method, path)
        documented.add((path, method))
    for path, method in expected:
        assert (canonical(path), method) in documented, ('Missing Bruno request', path, method)
    return schema


if __name__ == '__main__':
    schema = check()
    if len(sys.argv) > 1:
        Path(sys.argv[1]).write_text(json.dumps(schema, indent=2) + '\n')
    print(f"OpenAPI/Bruno contracts OK ({len(schema['paths'])} paths)")
