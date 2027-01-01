"""Config-driven NASA FIRMS Area SP acquisition, replay and cache validation."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re

from . import core
from .acquisition import _date, _interval, _require, validate_acquisition_receipt
from .configuration import STARTS, acquisition_options, preview_schedule, runtime_options
from .scientific import validate_raw_csv_header

AVAILABILITY = core.HOST + '/api/data_availability/csv/[MAP_KEY]/ALL'
ENDPOINT = core.HOST + '/api/area/csv/[MAP_KEY]/[SOURCE]/[BBOX]/[DAYS]/[START]'
BASIS = 'FIRMS SP availability and contiguous, verified Area API responses'
BATCH_SCOPE = ('method', 'source', 'processing_status', 'bbox', 'batch_days', 'checked_start', 'checked_end')


def _digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def batch_id(entry):
    return _digest({key: entry[key] for key in BATCH_SCOPE})


def batch_file(entry):
    return f"api-batches/{entry['batch_id'][:24]}/{entry['sha256'][:24]}.csv"


def _now():
    return datetime.now(timezone.utc).isoformat()


def _publish(path, data):
    temporary = path.with_suffix('.partial')
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _reader(raw):
    text = raw.decode('utf-8-sig')
    _require('\0' not in text, 'Invalid CSV encoding')
    reader = csv.reader(io.StringIO(text, newline=''), strict=True)
    names = next(reader, [])
    _require(names and all(k and k == k.strip() for k in names)
             and len(names) == len(set(k.lower() for k in names)), 'Invalid CSV header')
    return names, reader


def _fetch(url, c, key):
    raw, _ = core.get_bytes(url, c)
    if not raw.strip() or key.encode('ascii') in raw:
        raise core.ArchiveError('NASA returned empty or unsafe data. Batch checkpoint not advanced')
    return raw


def _key(c):
    value = core.map_key(c)
    if not value:
        raise core.ArchiveError('A locally configured FIRMS_MAP_KEY is required for Area API intake')
    return value


def _availability(c, required):
    if not required:
        return {}
    key = _key(c)
    raw = _fetch(AVAILABILITY.replace('[MAP_KEY]', key), c, key)
    try:
        names, reader = _reader(raw)
        fields = ('data_id', 'min_date', 'max_date')
        _require(set(fields) <= set(names), 'Availability header is missing fields')
        sources = {}
        for cells in reader:
            row = dict(zip(names, cells, strict=True))
            source = row['data_id']
            if source not in required:
                continue
            _require(source not in sources, 'Duplicate availability')
            sources[source] = {name: row[name] for name in fields}
            for name in ('min_date', 'max_date'):
                _date(row[name], name)
        _require(set(sources) == set(required), 'Missing requested SP product')
    except (ValueError, TypeError, csv.Error, KeyError):
        raise core.ArchiveError('NASA SP availability response is invalid or incomplete') from None
    for source, (start, end) in required.items():
        if not sources[source]['min_date'] <= start <= end <= sources[source]['max_date']:
            raise core.ArchiveError(f'FIRMS {source} availability does not cover the required {start} to {end} interval')
    core.write_json(Path(c['downloads']) / 'sp-availability.json',
                    {'endpoint': AVAILABILITY, 'retrieved_utc': _now(), 'sources': sources,
                     'sha256': hashlib.sha256(raw).hexdigest()})
    return sources


def preview(c):
    """Load the configured polygon and schedule, without keys, writes or HTTP."""
    policy = acquisition_options(c)
    runtime_options(c)
    schedule = preview_schedule(c['sources'], c['selected_years'], policy)
    if policy['method'] == 'area_api':
        core.Geography(c['geography'], area=True).check_bbox(policy['bbox'])
    return {'acquisition_policy': policy, 'availability_checked': False, **schedule}


def _item(source, year, policy, start=None, end=None, availability=None, *, probe=False):
    info = {'source': source, 'year': year, 'method': 'api_sp',
            'bbox': policy['bbox'], 'batch_days': policy['batch_days']}
    if start is None:
        return {**info, 'status': 'structurally_unavailable', 'reason': 'Before source temporal coverage'}
    info.update(status='available', checked_start=start, checked_end=end, processing_status='SP',
                coverage_basis=BASIS, provider_updated=availability['max_date'],
                url=ENDPOINT, availability=availability)
    prefix = 'probe' if probe else 'area'
    info['filename'] = f'{prefix}_{source}_{year}_{_digest(info)[:20]}.csv'
    return info


def plan(c):
    schedule = preview(c)
    policy = schedule['acquisition_policy']
    scopes, required = {}, {}
    for source, details in schedule['products'].items():
        active = details['intervals']
        if active:
            required[source] = (active[0]['start'], active[-1]['end'])
            scopes.update({(source, obj['year']): obj for obj in active})
    available = _availability(c, required)
    items = []
    for source in c['sources']:
        for year in c['selected_years']:
            window = scopes.get((source, year), {})
            items.append(_item(source, year, policy, window.get('start'), window.get('end'), available.get(source)))
    result = {'contract': 'ghana-firms-download-plan-v1', 'sources': c['sources'],
              'years': c['selected_years'], 'acquisition_policy': policy, 'items': items}
    # A plan records intent only. A failed refresh leaves the last downloaded scope reusable.
    core.write_json(Path(c['output']) / 'request-plan.json', result)
    return result


def validate_scope(item, policy, *, annual=True):
    """Reject a substituted request, malformed provider evidence or partial annual coverage."""
    source, year = item['source'], item['year']
    _require(item.get('method') == 'api_sp' and item.get('bbox') == policy['bbox']
             and type(item.get('batch_days')) is int and item['batch_days'] == policy['batch_days'],
             'Area request differs from acquisition policy')
    start = max(STARTS[source], f'{year}-01-01')
    end = f'{year}-12-31'
    if annual and start > end:
        _require(item.get('status') == 'structurally_unavailable' and item.get('checked_start') is None
                 and item.get('checked_end') is None, 'Expected a pre-operational source year')
        return
    if annual:
        _require(item.get('status') == 'available', 'Operational Area source-year must be available')
    first, last = _interval(item)
    _require(str(first) >= start and (not annual or (str(first) == start and str(last) == end)),
             'Area scope must cover the entire effective source-year')
    evidence = item.get('availability')
    _require(isinstance(evidence, dict) and set(evidence) == {'data_id', 'min_date', 'max_date'}
             and evidence['data_id'] == source
             and _date(evidence['min_date'], 'Availability start') <= first <= last
             <= _date(evidence['max_date'], 'Availability end')
             and item.get('provider_updated') == evidence['max_date'],
             'Area scope not supported by SP availability')
    _require(item.get('coverage_basis') == BASIS, 'Unexpected Area coverage basis')


def probe(c, source, start, end):
    """Fetch a bounded diagnostic sample, never admitting it as an annual download."""
    policy = acquisition_options(c)
    _require(policy['method'] == 'area_api' and source in c['sources'], 'Choose a configured Area SP source')
    first, last = _date(start, 'Probe start'), _date(end, 'Probe end')
    _require(start >= STARTS[source] and first <= last and first.year == last.year
             and first.year in c['selected_years'], 'Invalid probe interval for configured source')
    preview(c)
    available = _availability(c, {source: (start, end)})
    item = _item(source, first.year, policy, start, end, available[source], probe=True)
    target = Path(c['downloads']) / item['filename']
    return download_api(c, item, target, target.with_suffix('.receipt.json'), probe=True)


def _validate_bytes(raw, expected):
    names, table = _reader(raw)
    validate_raw_csv_header(names, expected['source'])
    west, south, east, north = expected['bbox']
    rows = 0
    for cells in table:
        row = dict(zip(names, cells, strict=True))
        _require(expected['checked_start'] <= row['acq_date'] <= expected['checked_end'], 'Date outside batch')
        normalized = core.normalize(row, expected['source'], 'unbound', int(expected['checked_start'][:4]))
        _require(normalized and west <= normalized['longitude'] <= east
                 and south <= normalized['latitude'] <= north, 'Non-SP or out-of-bounds row')
        rows += 1
    return rows, names


def _reuse(root, pointer, expected, options):
    """Only a verified receipt and schema-valid bytes can satisfy a request."""
    if options['refresh_api_batches'] or not pointer.is_file():
        return None
    try:
        saved = json.loads(pointer.read_text(encoding='utf-8'))
        stamp = datetime.fromisoformat(saved['verified_utc'])
        age = (datetime.now(timezone.utc) - stamp).total_seconds()
        if not 0 <= age <= 3600 * options['api_batch_max_age_hours']:
            return None
        digest = saved['sha256']
        if not re.fullmatch(r'[a-f0-9]{64}', digest):
            return None
        path = root / batch_file({**expected, 'sha256': digest})
        receipt = path.with_suffix('.receipt.json')
        if path.is_symlink() or receipt.is_symlink() or core.sha(receipt) != saved['receipt_sha256']:
            return None
        info = json.loads(receipt.read_text(encoding='utf-8'))
        raw = path.read_bytes()
        if hashlib.sha256(raw).hexdigest() != digest:
            return None
        count, names = _validate_bytes(raw, expected)
        if (info != {**expected, 'rows': count, 'sha256': digest, 'retrieved_utc': info['retrieved_utc']}
                or datetime.fromisoformat(info['retrieved_utc']) > stamp):
            return None
        return {**info, 'file': batch_file(info)}, names
    except (ValueError, KeyError, TypeError, OSError, csv.Error):
        return None


def _batch(c, item, day, stop, options, header):
    root = Path(c['downloads']).resolve()
    fields = {'source': item['source'], 'method': 'api_sp', 'processing_status': 'SP',
              'bbox': item['bbox'], 'batch_days': item['batch_days'],
              'checked_start': str(day), 'checked_end': str(stop)}
    fields['batch_id'] = batch_id(fields)
    folder = root / 'api-batches' / fields['batch_id'][:24]
    _require(folder.resolve().is_relative_to(root), 'Unsafe batch cache location')
    folder.mkdir(parents=True, exist_ok=True)
    pointer = folder / 'active.json'
    cached = _reuse(root, pointer, fields, options)
    if cached:
        _require(header is None or cached[1] == header, 'Batch schema changed within the source-year')
        return cached
    key = _key(c)
    bbox = ','.join(str(x) for x in item['bbox'])
    url = f"{core.HOST}/api/area/csv/{key}/{item['source']}/{bbox}/{(stop - day).days + 1}/{day}"
    raw = _fetch(url, c, key)
    try:
        count, names = _validate_bytes(raw, fields)
        _require(header is None or names == header, 'Unexpected batch schema change')
    except (ValueError, TypeError, KeyError, csv.Error):
        raise core.ArchiveError('NASA API batch is invalid, outside scope, or not SP. Batch checkpoint not advanced') from None
    info = {**fields, 'sha256': hashlib.sha256(raw).hexdigest(), 'rows': count, 'retrieved_utc': _now()}
    path = root / batch_file(info)
    receipt = path.with_suffix('.receipt.json')
    _publish(path, raw)
    if receipt.is_file() and not receipt.is_symlink():
        try:
            prior = json.loads(receipt.read_text(encoding='utf-8'))
            if (prior == {**info, 'retrieved_utc': prior['retrieved_utc']}
                    and datetime.fromisoformat(prior['retrieved_utc']) <= datetime.now(timezone.utc)):
                info = prior
        except (ValueError, TypeError, KeyError):
            pass
    core.write_json(receipt, info)
    core.write_json(pointer, {'verified_utc': _now(), 'sha256': info['sha256'], 'receipt_sha256': core.sha(receipt)})
    return {**info, 'file': batch_file(info)}, names


def _annual_filename(request, batches):
    identity = _digest([(b['batch_id'], b['sha256']) for b in batches])[:20]
    return f"{request['filename'][:-4]}_{identity}.csv"


def validate_download(item, policy, batches):
    validate_scope(item, policy)
    if item['status'] == 'structurally_unavailable':
        return
    expected = _item(item['source'], item['year'], policy, item['checked_start'],
                     item['checked_end'], item['availability'])
    expected['filename'] = _annual_filename(expected, batches)
    _require(item == expected, 'Downloaded request identity does not match the annual Area policy')


def download_api(c, item, dst, receipt, *, probe=False):
    policy, options = acquisition_options(c), runtime_options(c)
    _require(policy['method'] == 'area_api', 'An explicit Area acquisition configuration is required')
    validate_scope(item, policy, annual=not probe)
    start, end = _interval(item)
    root = Path(c['downloads']).resolve()
    expected = _item(item['source'], item['year'], policy, str(start), str(end), item['availability'], probe=probe)
    _require(expected == item and dst.resolve() == root / item['filename']
             and receipt == dst.with_suffix('.receipt.json'), 'Invalid Area destination or request')
    day, batches, names = start, [], None
    while day <= end:
        stop = min(day + timedelta(days=policy['batch_days'] - 1), end)
        result, names = _batch(c, item, day, stop, options, names)
        batches.append(result)
        day = stop + timedelta(days=1)
    if not probe:
        item['filename'] = _annual_filename(item, batches)
        dst = root / item['filename']
        receipt = dst.with_suffix('.receipt.json')
    temporary = dst.with_suffix('.partial')
    try:
        with temporary.open('w', encoding='utf-8', newline='') as target:
            writer = csv.writer(target, lineterminator='\n')
            writer.writerow(names)
            for info in batches:
                with (root / info['file']).open(encoding='utf-8-sig', newline='') as stream:
                    table = csv.reader(stream, strict=True)
                    _require(next(table, None) == names, 'Inconsistent Area batch header')
                    writer.writerows(table)
        os.replace(temporary, dst)
    finally:
        temporary.unlink(missing_ok=True)
    data = {**item, 'sha256': core.sha(dst), 'batches': batches, 'retrieved_utc': _now()}
    try:
        validate_acquisition_receipt(item, data, dst, root)
    except ValueError as exc:
        raise core.ArchiveError(str(exc)) from None
    if receipt.is_file() and not receipt.is_symlink():
        try:
            prior = json.loads(receipt.read_text(encoding='utf-8'))
            if (prior == {**data, 'retrieved_utc': prior['retrieved_utc']}
                    and datetime.fromisoformat(prior['retrieved_utc']) <= datetime.now(timezone.utc)):
                return prior
        except (ValueError, KeyError, TypeError):
            pass
    core.write_json(receipt, data)
    return data


LINEAGE = ('source_row', 'batch_id', 'batch_row', 'observation_id', 'disposition',
           'frp_mw', 'national_mask', 'reference_mask')


def batch_rows(batches):
    for batch in batches:
        for offset in range(1, batch['rows'] + 1):
            yield batch['batch_id'], offset


def write_lineage(rows, writer, geography, qa):
    """Keep a join to raw SP measurements, including duplicate and rejected rows."""
    import shapely
    points = shapely.points([r[0]['longitude'] for r in rows], [r[0]['latitude'] for r in rows])
    reference = shapely.intersects(geography.reference, points)
    national = set(geography.layers['ghana'][0].query(points, predicate='intersects')[0])
    for index, (record, position, batch, offset, duplicate) in enumerate(rows):
        inside, pinned = index in national, bool(reference[index])
        if inside != pinned:
            qa['national_reference_disagreements'] += 1
        outcome = 'duplicate' if duplicate else ('retained' if inside else 'outside')
        if not duplicate:
            _require(inside == bool(record['district_id']), 'National and district assignment differ')
        writer.writerow((position, batch, offset, record['id'], outcome, record['frp_mw'],
                         int(inside), int(pinned)))
    rows.clear()


def verify_lineage(root, part):
    """Reconcile batch rows, dispositions, FRP and accepted IDs against the archive."""
    path = part.get('lineage_path')
    _require(isinstance(path, str) and path == Path(part['path']).with_suffix('.lineage.csv').as_posix(),
             'Area source lineage is missing or misplaced')
    trace = (root / path).resolve()
    _require(trace.is_relative_to(root) and trace.is_file() and core.sha(trace) == part.get('lineage_sha256'),
             'Source lineage checksum mismatch')
    counts = {'retained': 0, 'duplicate': 0, 'outside': 0}
    seen, disagreements = {}, 0
    with trace.open(encoding='utf-8', newline='') as f, (root / part['path']).open(encoding='utf-8', newline='') as canonical:
        records = csv.DictReader(canonical)
        rows = csv.DictReader(f, strict=True)
        _require(rows.fieldnames == list(LINEAGE), 'Unexpected lineage schema')
        for position, (batch, offset) in enumerate(batch_rows(part['acquisition']['batches']), 1):
            row = next(rows, None)
            _require(row and None not in row and None not in row.values()
                     and row['batch_id'] == batch and row['batch_row'] == str(offset)
                     and row['source_row'] == str(position) and row['national_mask'] in ('0', '1')
                     and row['reference_mask'] in ('0', '1'), 'Invalid raw row lineage')
            obs = row['observation_id']
            values = row['frp_mw'], row['national_mask'], row['reference_mask']
            expected = 'duplicate' if obs in seen else ('retained' if row['national_mask'] == '1' else 'outside')
            _require(row['disposition'] == expected and values == seen.setdefault(obs, values),
                     'Invalid lineage disposition or duplicate measurements')
            if expected == 'retained':
                record = next(records, None)
                _require(record and record['id'] == obs and record['frp_mw'] == row['frp_mw'],
                         'Canonical row and retained source FRP or ID differ')
            counts[expected] += 1
            disagreements += int(row['national_mask'] != row['reference_mask'])
        _require(next(records, None) is None and next(rows, None) is None, 'Unexpected extra source or canonical rows')
    qa = part['qa']
    _require(counts['retained'] == qa['retained'] and counts['outside'] == qa['outside_governed_ghana']
             and counts['duplicate'] == qa['duplicates'] and disagreements == qa['national_reference_disagreements'],
             'Area lineage counters do not reconcile')
