"""Offline area acquisition and replay tests."""
from copy import deepcopy
import csv
import io
from pathlib import Path

import pytest

from ghana_fire_archive import api, area, core
from ghana_fire_archive.configuration import acquisition_options, ConfigurationError, load_yaml, preview_schedule

PRESET = Path(__file__).resolve().parents[1] / 'configs/rp1.yaml'
BOX = [-3.6, 4.4, 1.6, 11.5]
AVAIL = (b'data_id,min_date,max_date\nMODIS_SP,2000-11-01,2024-12-31\n'
         b'VIIRS_SNPP_SP,2012-01-20,2024-12-31\n')
KEY = 'test-local-dummy-key'


def obs(**change):
    return {'latitude':'8.1','longitude':'-1','brightness':'330','bright_t31':'300',
            'scan':'1','track':'1','acq_date':'2024-01-01','acq_time':'230',
            'satellite':'Terra','instrument':'MODIS','confidence':'80','version':'61.03',
            'frp':'4.07','daynight':'N','type':'0', **change}


def table(*rows):
    buf = io.StringIO(newline='')
    writer = csv.DictWriter(buf, fieldnames=obs().keys(), lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue().encode()


@pytest.fixture
def conf(tmp_path, monkeypatch):
    c = api.load_config(PRESET, year=2024)
    c.update(sources=['MODIS_SP'], output=str(tmp_path/'run'), downloads=str(tmp_path/'raw'))
    monkeypatch.setattr(core, 'map_key', lambda config: KEY)
    monkeypatch.setattr(core.requests, 'get', forbidden)
    monkeypatch.setattr(core, 'catalogue', forbidden)
    return c


def forbidden(*args, **kwargs):
    pytest.fail('Unexpected network, key or country route')


def capture(monkeypatch, data, availability=AVAIL):
    requests = []

    def respond(url, config):
        if url == area.AVAILABILITY.replace('[MAP_KEY]', KEY):
            return availability, {}
        assert url.startswith(core.HOST + '/api/area/csv/' + KEY + '/')
        requests.append(url)
        return (data(url) if callable(data) else data), {}

    monkeypatch.setattr(core, 'get_bytes', respond)
    return requests


def test_offline_preview_complete_without_writes(tmp_path, monkeypatch):
    monkeypatch.setattr(core, 'map_key', forbidden)
    monkeypatch.setattr(core, 'get_bytes', forbidden)
    c = api.load_config(PRESET)
    c.update(downloads=str(tmp_path/'absent_raw'), output=str(tmp_path/'absent_output'))
    schedule = api.preview(c)
    assert (schedule['families'], schedule['batches']) == (37, 2707)
    assert schedule['acquisition_policy']['bbox'] == BOX
    assert schedule['products']['VIIRS_SNPP_SP']['intervals'][0] == {
        'year': 2012, 'start':'2012-01-20', 'end':'2012-12-31', 'batches':70}
    assert not schedule['availability_checked'] and not list(tmp_path.iterdir())
    policy = dict(c['acquisition'],batch_days=1)
    assert preview_schedule(['MODIS_SP'], [2024], policy)['batches'] == 366


@pytest.mark.parametrize('change', [
    {'method':'guess'}, {'batch_days':True}, {'batch_days':0}, {'batch_days':6},
    {'batch_days':'5'}, {'bbox':[1,2,1,5]}, {'bbox':[0,True,1,4]},
    {'bbox':[0,2,3,float('nan')]}, {'allow_country_fallback':True},
    {'allow_country_fallback':0}, {'typo':5}])
def test_reject_unknown_or_ambiguous_policy(change):
    policy = load_yaml(PRESET)['acquisition']
    with pytest.raises(ConfigurationError):
        acquisition_options({'acquisition':dict(policy,**change)})


@pytest.mark.parametrize('extra', ['unsupported: 0', 'country: Ghana', 'acquisition: {method: country_annual}'])
def test_strict_yaml_before_key(tmp_path, monkeypatch, extra):
    monkeypatch.setattr(core, 'map_key', forbidden)
    path = tmp_path/'invalid.yaml'
    path.write_text(PRESET.read_text() + '\n' + extra + '\n')
    with pytest.raises(core.ArchiveError):
        api.load_config(path)


def test_insufficient_national_bbox_rejected_before_key(conf, monkeypatch):
    monkeypatch.setattr(core, 'map_key', forbidden)
    conf['acquisition']['bbox'] = [-3, 4, 2, 12]
    with pytest.raises(core.ArchiveError, match='enclose'):
        api.make_plan(conf)


@pytest.mark.parametrize('availability', [
    AVAIL.replace(b'2000-11-01', b'2024-01-02'),
    AVAIL.replace(b'2024-12-31', b'2024-12-30'),
    AVAIL.replace(b'2024-12-31', b'2024-13-01'),
    AVAIL.replace(b'MODIS_SP', b'MODIS_NRT'),
    AVAIL + b'MODIS_SP,2000-11-01,2024-12-31\n',
    b'<html>Authentication failure</html>',
    KEY.encode(),
])
def test_incomplete_availability_blocks_download(conf, monkeypatch, availability):
    requests = capture(monkeypatch, table(), availability)
    with pytest.raises(core.ArchiveError) as error:
        api.download(conf)
    assert not requests and KEY not in str(error.value)
    assert not (Path(conf['output'])/'download-plan.json').exists()


def test_country_configuration_has_no_key_or_area_fallback(conf, monkeypatch):
    conf['acquisition'] = {'method':'country_annual'}
    monkeypatch.setattr(core, 'map_key', forbidden)
    monkeypatch.setattr(core, 'get_bytes', forbidden)
    monkeypatch.setattr(core, 'catalogue', lambda *a: [])
    assert api.make_plan(conf)['items'][0]['status'] == 'unavailable'


def test_probe_intervals_and_credentials(conf, monkeypatch):
    requests = capture(monkeypatch, table())
    conf['acquisition'].update(batch_days=2, bbox=[-4.,4.,2.,12.])
    receipt = api.probe(conf, 'MODIS_SP', '2024-02-28', '2024-03-01')
    assert [url.split('/MODIS_SP/')[1] for url in requests] == [
        '-4.0,4.0,2.0,12.0/2/2024-02-28', '-4.0,4.0,2.0,12.0/1/2024-03-01']
    assert [b['rows'] for b in receipt['batches']] == [0,0]
    assert not (Path(conf['output'])/'download-plan.json').exists()
    for file in Path(conf['downloads']).rglob('*'):
        if file.is_file():
            assert KEY.encode() not in file.read_bytes()
    assert api.probe(conf, 'MODIS_SP', '2024-02-28', '2024-03-01') == receipt
    assert len(requests) == 2


@pytest.mark.parametrize('raw', [
    b'', b'invalid key', KEY.encode(), b'<html>failure</html>',
    table(obs(acq_time='2460')), table(obs(acq_date='2024-01-06')), table(obs(version='6.1NRT')),
    table(obs(version='61')), table(obs(satellite='N')), table(obs(instrument='VIIRS')), table(obs(longitude='1.61')),
    table(obs(latitude='4.39')), table(obs(frp='nan')), table(obs(frp='-1')),
    table(obs()) + b'incomplete,row\n'])
def test_bad_response_never_advances_checkpoint(conf, monkeypatch, raw):
    capture(monkeypatch, raw)
    with pytest.raises(core.ArchiveError, match='checkpoint not advanced') as error:
        api.probe(conf, 'MODIS_SP', '2024-01-01', '2024-01-05')
    assert KEY not in str(error.value)
    assert not list(Path(conf['downloads']).rglob('*.csv'))
    assert not list(Path(conf['downloads']).rglob('active.json'))


def test_cache_tamper_and_force_refresh_preserve_accepted_bytes(conf, monkeypatch):
    def sample():
        return api.probe(conf, 'MODIS_SP', '2024-01-01', '2024-01-05')['batches'][0]
    requests = capture(monkeypatch, table(obs()))
    original = sample()
    root = Path(conf['downloads'])
    path = root / original['file']
    path.write_bytes(table(obs(latitude='4.0')))
    assert sample() == original and len(requests) == 2
    assert path.read_bytes() == table(obs())
    receipt = path.with_suffix('.receipt.json')
    receipt.write_text('corrupt')
    assert sample()['batch_id'] == original['batch_id'] and len(requests) == 3
    conf['refresh_api_batches'] = True
    capture(monkeypatch, table(obs(frp='0.01')))
    refreshed = sample()
    assert refreshed['batch_id'] == original['batch_id'] and refreshed['file'] != original['file']
    assert path.read_bytes() == table(obs())
    conf['acquisition']['bbox'] = [-3.8,4.4,1.6,11.5]
    assert sample()['batch_id'] != original['batch_id']


def test_full_area_year_lineage_frp_and_keyless_replay(conf, monkeypatch):
    data = table(obs(),obs(),obs(frp='4.08'),obs(latitude='4.5'),obs(frp=''),obs(frp='0'))
    requests = capture(monkeypatch, lambda url: data if url.endswith('2024-01-01') else table())
    plan = api.download(conf)
    assert len(requests) == 74 and requests[-1].endswith('/1/2024-12-31')
    output = Path(conf['output'])
    root = Path(conf['downloads'])
    saved = (output/'download-plan.json').read_bytes()
    conf['refresh_api_batches'] = True
    capture(monkeypatch, lambda url: table(obs(frp='90')) if url.endswith('2024-01-01') else b'error')
    with pytest.raises(core.ArchiveError):
        api.download(conf)
    assert (output/'download-plan.json').read_bytes() == saved
    monkeypatch.setattr(core, 'map_key', forbidden)
    monkeypatch.setattr(core, 'get_bytes', forbidden)
    manifest, _ = api.prepare_and_export(conf)
    part = manifest['partitions'][0]
    assert manifest['complete_requested_scope'] and manifest['acquisition_policy'] == conf['acquisition']
    assert part['qa']['outside_governed_ghana'] == part['qa']['duplicates'] == 1
    assert part['qa']['source_rows'] == 6 and part['record_count'] == 4
    assert part['acquisition']['batch_count'] == 74
    assert part['geography_sha256']['ghana'] == core.sha(Path(conf['geography'])/'national.geojson')
    with (output/part['path']).open(newline='') as stream:
        assert [r['frp_mw'] for r in csv.DictReader(stream)] == ['4.07','4.08','','0.0']
    trace = output/part['lineage_path']
    with trace.open(newline='') as stream:
        assert [r['disposition'] for r in csv.DictReader(stream)] == [
            'retained','duplicate','retained','outside','retained','retained']
    assert api.validate_archive(output/'archive-manifest.json')['passed']
    from ghana_fire_archive.acquisition import validate_archive_obligations
    for kind in ('policy','fallback','interval','batch','rows','absent'):
        altered = deepcopy(manifest)
        family = altered['partitions'][0]
        if kind == 'policy':
            altered['acquisition_policy']['bbox'][0] -= 0.1
        elif kind == 'fallback':
            altered['acquisition_policy']['allow_country_fallback'] = True
        elif kind == 'interval':
            altered['source_coverage'][0]['checked_end'] = '2024-12-30'
        elif kind == 'batch':
            family['acquisition']['batches'][0]['batch_days'] = 4
        elif kind == 'rows':
            family['qa']['source_rows'] += 1
        else:
            del family['acquisition']
        with pytest.raises(ValueError):
            validate_archive_obligations(altered)
    assert api.prepare_and_export(conf,plan)[0]['partitions'][0] == part
    trace.write_text(trace.read_text().replace('4.07','9.99'))
    with pytest.raises(core.ArchiveError, match='lineage'):
        api.validate_archive(output/'archive-manifest.json')
    restored, _ = api.prepare_and_export(conf,plan)
    assert restored['partitions'][0]['lineage_sha256'] == part['lineage_sha256']
    (root/part['acquisition']['batches'][0]['file']).write_bytes(b'corrupt')
    with pytest.raises(core.ArchiveError, match='checksum'):
        core.prepare(conf,plan)
    assert api.validate_archive(output/'archive-manifest.json')['passed']

class Response:
    def __init__(self, status, data=b'csv', headers=None):
        self.status_code = status
        self.content = data
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *errors):
        return False


def test_transport_retries_transient_errors_respects_backoff(monkeypatch):
    sleeps = []
    replies = iter((Response(429, headers={'Retry-After':'3'}), Response(503), Response(200)))

    def get(url, *, timeout, allow_redirects):
        assert timeout == 2.5 and not allow_redirects
        return next(replies)

    monkeypatch.setattr(core.time, 'sleep', sleeps.append)
    monkeypatch.setattr(core.requests, 'get', get)
    raw, _ = core.get_bytes('https://example.invalid', {'retries':3,'timeout_seconds':2.5})
    assert raw == b'csv' and 3 in sleeps and 2 in sleeps


@pytest.mark.parametrize('status', [301,401,403,404,429,500,206,200])
def test_transport_rejects_redirect_errors_and_partial_responses(monkeypatch, status):
    monkeypatch.setattr(core.time, 'sleep', lambda _: None)
    monkeypatch.setattr(core.requests, 'get', lambda *a, **kw: Response(
        status, data=KEY.encode(), headers={'Content-Length':'99999', 'Retry-After':'600'}))
    with pytest.raises(core.ArchiveError) as error:
        core.get_bytes('https://example.invalid/' + KEY, {'retries':1})
    assert KEY not in str(error.value)


def test_structural_only_scope_no_key(conf, monkeypatch):
    conf.update(sources=['VIIRS_SNPP_SP'], selected_years=[2011])
    monkeypatch.setattr(core, 'map_key', forbidden)
    monkeypatch.setattr(core, 'get_bytes', forbidden)
    plan = api.make_plan(conf)
    assert plan['items'][0]['status'] == 'structurally_unavailable'


def test_year_launch_scope_and_missing_key(conf, monkeypatch):
    conf.update(sources=['VIIRS_SNPP_SP'],selected_years=[2011,2012])
    requests = capture(monkeypatch, table())
    plan = api.make_plan(conf)
    assert plan['items'][0]['status'] == 'structurally_unavailable'
    assert plan['items'][1]['checked_start'] == '2012-01-20'
    assert plan['items'][1]['checked_end'] == '2012-12-31'
    assert not requests
    monkeypatch.setattr(core, 'map_key', lambda _: '')
    with pytest.raises(core.ArchiveError, match='FIRMS_MAP_KEY'):
        api.download(conf)


@pytest.mark.parametrize('start,end', [
    ('2024-02-30','2024-03-01'), ('2024-01-01','2025-01-01'), ('2024-12-31','2024-12-30'),
    ('20240101','2024-01-02'), ('2023-01-01','2023-01-01'),
])
def test_invalid_probe_before_lookup(conf, monkeypatch, start, end):
    monkeypatch.setattr(core, 'map_key', forbidden)
    with pytest.raises(ValueError):
        api.probe(conf, 'MODIS_SP', start, end)


def test_standalone_default_preview(monkeypatch, capsys):
    from ghana_fire_archive import cli
    import json
    monkeypatch.setattr(core, 'map_key', forbidden)
    monkeypatch.setattr(core, 'get_bytes', forbidden)
    cli.main(['preview'])
    preview = json.loads(capsys.readouterr().out)
    assert preview['acquisition_policy']['method'] == 'area_api'
    assert preview['batches'] == 2707
