"""Strict UTF-8/JSON boundary. Errors contain safe codes, never raw payloads."""
import json
import math
import re
from .models import Measurement, SCHEMA, VERSION, MAX_INTEGER
from mqtt_capture.environment_topics import IDENTIFIER

class MeasurementError(ValueError):
    pass

def identifier(value):
    return type(value) is str and re.fullmatch(IDENTIFIER, value) is not None

def require(condition, reason):
    if not condition:
        raise MeasurementError(reason)

def unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate_json_key')
        result[key] = value
    return result

def constant(value):
    raise MeasurementError('nonfinite_value')

def validate(payload):
    try:
        require(isinstance(payload, bytes) and len(payload) <= 4096, 'payload_size_or_type')
        r = json.loads(payload.decode('utf-8'), object_pairs_hook=unique, parse_constant=constant)
        required = {'schema', 'version', 'device', 'sensor_id', 'quantity', 'value', 'unit'}
        optional = {'boot_id', 'seq', 'measured_monotonic_us'}
        require(type(r) is dict and required <= set(r) <= required | optional, 'measurement_fields')
        require(r['schema'] == SCHEMA and type(r['version']) is int and r['version'] == VERSION,
                'measurement_version')
        require(identifier(r['device']) and identifier(r['sensor_id']), 'identifier')
        require(r['quantity'] == 'illuminance', 'unsupported_quantity')
        require(r['unit'] == 'lx', 'incompatible_unit')
        require(type(r['value']) in (int, float) and math.isfinite(r['value']) and r['value'] >= 0,
                'invalid_value')
        if 'boot_id' in r:
            require(identifier(r['boot_id']), 'boot_id')
        for field in ('seq', 'measured_monotonic_us'):
            if field in r:
                require(type(r[field]) is int and 0 <= r[field] <= MAX_INTEGER, field)
        return Measurement(**{k: v for k, v in r.items() if k not in ('schema', 'version')})
    except MeasurementError:
        raise
    except (ValueError, TypeError, UnicodeError, OverflowError, RecursionError):
        raise MeasurementError('invalid_json_or_fields') from None
