"""P1.3a additive source contract; no broker or acquisition changes."""
import asyncio
from types import SimpleNamespace
import pytest
from fastapi.testclient import TestClient
from backend.app import main
from mqtt_capture.replay_app import provenance

pytestmark = pytest.mark.unit

@pytest.mark.parametrize('acquisition', ['frames', 'legacy', None])
def test_direct_runtime_is_independent_of_simulation_config(monkeypatch, acquisition):
    async def isolated_stub(hub):
        if acquisition:
            hub.consumer = SimpleNamespace(mode=acquisition)
        await asyncio.Event().wait()
    monkeypatch.setenv('SMARTSPACE_SOURCE', 'ld2450')
    monkeypatch.setattr(main, 'run_radar', isolated_stub)
    with TestClient(main.create_app()) as client:
        assert client.get('/api/room').json()['simulation']['enabled'] is True
        assert client.get('/api/runtime').json() == {'mode':'ld2450','acquisition_mode':acquisition}


def test_simulator_runtime_and_assets():
    with TestClient(main.create_app()) as client:
        assert client.get('/api/runtime').json() == {'mode':'simulator'}
        assert client.get('/health').json()['simulation_enabled'] is True
        assert client.get('/static/js/runtime.mjs').status_code == 200


@pytest.mark.parametrize('kind,expected', [('synthetic','synthetic'),('physical_capture','physical_capture'),(None,'unknown'),('unspecified','unknown'),('other','unknown')])
def test_replay_provenance_never_assumes_real(kind, expected):
    assert provenance({'evidence_kind':kind}) == expected
    assert provenance({}) == 'unknown'
