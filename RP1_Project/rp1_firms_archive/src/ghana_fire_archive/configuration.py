"""Validate acquisition controls before reading credentials or contacting NASA."""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
import math
import re

import yaml

STARTS = {
    'MODIS_SP': '2000-11-01',
    'VIIRS_SNPP_SP': '2012-01-20',
    'VIIRS_NOAA20_SP': '2018-04-01',
    'VIIRS_NOAA21_SP': '2023-03-01',
}


class ConfigurationError(ValueError):
    """A named acquisition setting has an invalid value."""


def runtime_options(config):
    """Return typed defaults without mutating the caller's configuration."""
    retries = config.get('retries', 3)
    if isinstance(retries, bool) or not isinstance(retries, int) or retries < 1:
        raise ConfigurationError('retries must be a positive integer')
    options = {'retries': retries}
    for name, default in (('timeout_seconds', 120), ('api_batch_max_age_hours', 24)):
        value = config.get(name, default)
        if (isinstance(value, bool) or not isinstance(value, (int, float))
                or not math.isfinite(value) or value <= 0):
            raise ConfigurationError(f'{name} must be a finite positive number')
        options[name] = float(value)
    refresh = config.get('refresh_api_batches', False)
    if not isinstance(refresh, bool):
        raise ConfigurationError('refresh_api_batches must be a Boolean')
    options['refresh_api_batches'] = refresh
    return options


def filesystem_setting(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(f'{name} must be a nonempty filesystem path string')
    return value


class _StrictLoader(yaml.SafeLoader):
    """Prevent a repeated key from silently replacing a scientific control."""

    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        result = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node)
            if not isinstance(key, str) or key in result:
                raise ConfigurationError('Duplicate or non-string YAML key')
            result[key] = self.construct_object(value_node, deep=deep)
        return result


def acquisition_options(raw):
    """Validate the full policy. Unset policies apply to country-only configurations."""
    policy = raw.get('acquisition', {'method': 'country_annual'})
    if not isinstance(policy, dict):
        raise ConfigurationError('acquisition must be a mapping')
    if policy == {'method': 'country_annual'}:
        return dict(policy)
    if policy.get('method') != 'area_api':
        raise ConfigurationError('Invalid acquisition method or incompatible country settings')
    if set(policy) != {'method', 'bbox', 'batch_days', 'allow_country_fallback'}:
        raise ConfigurationError('Area acquisition requires exactly method, bbox, batch_days and allow_country_fallback')
    if policy['allow_country_fallback'] is not False:
        raise ConfigurationError('allow_country_fallback must be false')
    days = policy['batch_days']
    if type(days) is not int or not 1 <= days <= 5:
        raise ConfigurationError('batch_days must be an integer from 1 to 5')
    box = policy['bbox']
    if (not isinstance(box, list) or len(box) != 4
            or any(type(x) not in (float, int) or not -180 <= x <= 180 for x in box)
            or not (box[0] < box[2] and -90 <= box[1] < box[3] <= 90)):
        raise ConfigurationError('bbox must contain ordered WGS84 west, south, east, north coordinates')
    return {**policy, 'bbox': [float(x) for x in box]}


def selected_years(value):
    if type(value) is int:
        first = last = value
    elif isinstance(value, dict) and set(value) == {'start', 'end'}:
        first, last = value['start'], value['end']
    else:
        raise ConfigurationError('years must be an integer or {start,end}')
    if (type(first) is not int or type(last) is not int
            or not 2000 <= first <= last <= datetime.now(timezone.utc).year):
        raise ConfigurationError('Invalid year range')
    return list(range(first, last + 1))


def preview_schedule(sources, years, acquisition):
    """Return expected provider scopes without implying successful retrieval."""
    if (not isinstance(sources, list) or not sources
            or not all(isinstance(s, str) and s in STARTS for s in sources)
            or len(set(sources)) != len(sources)):
        raise ConfigurationError('Choose unique supported SP sources')
    if (not isinstance(years, list) or not years
            or not all(type(y) is int and 2000 <= y <= datetime.now(timezone.utc).year for y in years)
            or len(set(years)) != len(years)):
        raise ConfigurationError('Choose unique supported years')
    policy = acquisition_options({'acquisition': acquisition})
    products = {}
    for source in sources:
        item = products[source] = {'intervals': [], 'batches': 0, 'days': 0}
        launch = date.fromisoformat(STARTS[source])
        for year in years:
            start, end = max(date(year, 1, 1), launch), date(year, 12, 31)
            if end < start:
                continue
            days = (end - start).days + 1
            batches = math.ceil(days / policy.get('batch_days', days))
            item['intervals'].append({'year': year, 'start': str(start), 'end': str(end), 'batches': batches})
            item['batches'] += batches
            item['days'] += days
    return {'products': products, 'batches': sum(p['batches'] for p in products.values()),
            'families': sum(len(p['intervals']) for p in products.values())}


def load_yaml(path):
    """Parse a complete producer preset using only local, non-secret values."""
    try:
        raw = yaml.load(Path(path).read_text(encoding='utf-8-sig'), Loader=_StrictLoader)
    except (yaml.YAMLError, UnicodeError):
        raise ConfigurationError('Invalid YAML configuration') from None
    allowed = {'schema_version', 'years', 'sources', 'country', 'geography', 'downloads',
               'output_root', 'run_id', 'key_file', 'output', 'timeout_seconds', 'retries',
               'api_batch_max_age_hours', 'refresh_api_batches', 'acquisition'}
    if not isinstance(raw, dict) or type(raw.get('schema_version')) is not int or raw['schema_version'] != 1:
        raise ConfigurationError('Config schema_version must be 1')
    if set(raw) - allowed:
        raise ConfigurationError('Unsupported producer configuration key')
    if raw.get('country', 'Ghana') != 'Ghana':
        raise ConfigurationError('This governed geography supports Ghana only')
    if 'output' in raw and ('run_id' in raw or 'output_root' in raw):
        raise ConfigurationError('Explicit output conflicts with output_root/run_id')
    if 'run_id' in raw and (not isinstance(raw['run_id'], str)
                            or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,127}', raw['run_id'])):
        raise ConfigurationError('run_id must be a safe single directory name')
    for key in ('downloads', 'output_root', 'output', 'geography', 'key_file'):
        if key in raw and (key != 'key_file' or raw[key] is not None):
            filesystem_setting(raw[key], key)
    runtime_options(raw)
    preview_schedule(raw.get('sources'), selected_years(raw.get('years')), acquisition_options(raw))
    return raw
