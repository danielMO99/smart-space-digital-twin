"""MQTT adapter. Exact configured topics and payload identity must both match."""
from .validation import validate, MeasurementError

def ingest(environment, topic, payload, *, retain=False, dup=False, received_utc=None):
    with environment.lock:
        sensor_id = environment.by_topic.get(topic)
        if sensor_id is None:
            environment.unknown_messages += 1
            return 'unauthorized'
        s = environment.sensors[sensor_id]
        s.counters['received'] += 1
        try:
            m = validate(payload)
            if (m.sensor_id != sensor_id or m.device != s.config.device):
                raise MeasurementError('topic_identity_mismatch')
            if m.value < s.config.min_value or (s.config.max_value is not None and m.value > s.config.max_value):
                raise MeasurementError('outside_configured_range')
        except MeasurementError as error:
            return environment.reject(sensor_id, 'invalid', str(error))
        if retain:
            return environment.reject(sensor_id, 'retained', 'unknown_retained_age')
        if dup:
            return environment.reject(sensor_id, 'duplicates', 'mqtt_dup_conservative')
        return environment.accept(m, received_utc=received_utc)
