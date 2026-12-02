from pathlib import Path
from unittest.mock import patch

import pytest

from shared.artifacts import ArtifactLocation
from shared.artifacts.store import ArtifactStoreError, materialize
from app.services.strategy_discovery import discover_strategy_from_location
from app.db.models import User, UserRole
from test_api_contracts import account

SOURCE = '''"""Fixture strategy."""
class FixtureConfig(StrategyConfig):
    period: int = 12
class Fixture(Strategy):
    pass
'''


@pytest.mark.asyncio
@pytest.mark.parametrize('scheme', ['local', 's3', 'gs'])
async def test_discovery_registration_and_duplicate(api, db_factory, tmp_path, scheme):
    client, _ = api
    user, headers = await account(client, 'alice')
    # Cloud registration also checks ADMIN -> SYSTEM ownership.
    if scheme == 'gs':
        with db_factory() as db:
            import uuid
            db.get(User, uuid.UUID(user['id'])).role = UserRole.ADMIN
            db.commit()
    root = tmp_path / 'strategies'
    root.mkdir()
    (root / 'fixture.py').write_text(SOURCE)
    location = ArtifactLocation.from_parts('local://strategies' if scheme == 'local' else f'{scheme}://test-bucket', 'fixture.py')
    with patch('shared.artifacts.store.REPO_ROOT', tmp_path), patch('shared.artifacts.store.ARTIFACT_CACHE_DIR', tmp_path / 'cache'), patch('boto3.client') as s3, patch('google.cloud.storage.Client') as gs:
        s3.return_value.download_file.side_effect = lambda bucket, key, dest: Path(dest).write_text(SOURCE)
        gs.return_value.bucket.return_value.blob.return_value.download_to_filename.side_effect = lambda dest: Path(dest).write_text(SOURCE)
        discovered = discover_strategy_from_location(location)
        assert discovered.default_config == {'period': 12}
        assert discovered.class_name == 'Fixture'
        payload = {'source_url': location.source_url, 'source_path': location.source_path}
        response = await client.post('/api/v1/strategies', json=payload, headers=headers)
        assert response.status_code == 201, response.text
        assert response.json()['slug'] == 'fixture'
        assert response.json()['is_global'] == (scheme == 'gs')
        assert (await client.post('/api/v1/strategies', json=payload, headers=headers)).status_code == 409
        if scheme == 's3':
            s3.return_value.download_file.assert_called_once()
            assert s3.return_value.download_file.call_args.args[:2] == ('test-bucket', 'fixture.py')
        if scheme == 'gs':
            gs.return_value.bucket.assert_called_with('test-bucket')
            gs.return_value.bucket.return_value.blob.assert_called_with('fixture.py')


def test_local_traversal_and_missing_artifact(tmp_path):
    with patch('shared.artifacts.store.REPO_ROOT', tmp_path):
        with pytest.raises((ValueError, ArtifactStoreError)):
            materialize(ArtifactLocation.from_parts('local://strategies', '../secret.py'))
        with pytest.raises(FileNotFoundError):
            discover_strategy_from_location(ArtifactLocation.local_strategies('missing.py'))
