"""P3.2 additive HTTP identity, unchanged occupancy JSON and panel assets."""
from fastapi.testclient import TestClient
from backend.app.main import create_app
from backend.app.occupancy import OccupancyEngine


def test_occupancy_transport_identity_is_stable_until_engine_replaced():
    with TestClient(create_app()) as client:
        first=client.get('/api/occupancy');second=client.get('/api/occupancy')
        assert first.headers['x-occupancy-evaluation']==second.headers['x-occupancy-evaluation']
        assert first.headers['cache-control']=='no-store'
        assert 'evaluation_id' not in first.json()
        assert first.json()['schema_version']==1
        hub=client.app.state.hub
        with hub.lock:hub.occupancy=OccupancyEngine()
        assert client.get('/api/occupancy').headers['x-occupancy-evaluation']!=first.headers['x-occupancy-evaluation']


def test_new_app_run_has_distinct_evaluation_identity():
    ids=[]
    for _ in range(2):
        with TestClient(create_app()) as client:ids.append(client.get('/api/occupancy').headers['x-occupancy-evaluation'])
    assert ids[0]!=ids[1]


def test_dashboard_assets_are_served_without_new_write_routes():
    with TestClient(create_app()) as client:
        html=client.get('/').text
        for identifier in ('floor','occupancy-panel','occupancy-temporal','map-occupancy','targets','diagnostics'):
            assert f'id="{identifier}"' in html
        for module in ('occupancy.mjs','occupancy-ui.mjs'):
            response=client.get('/static/js/'+module)
            assert response.status_code==200 and 'javascript' in response.headers['content-type']
        assert client.post('/api/occupancy',json={}).status_code==405
        # P3.3a adds a read-only endpoint; no synthetic sensor appears by default.
        assert client.get('/api/environment').json()['sensors']==[]
        assert client.post('/api/environment',json={}).status_code==405
