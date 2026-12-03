"""Exact environmental telemetry allowlist syntax; no backend dependency."""
import re

IDENTIFIER = r'[A-Za-z0-9][A-Za-z0-9_-]{0,63}'
ENVIRONMENT_TOPIC = 'smartspace/esp32/environment/room_illuminance/illuminance/v1'

def is_environment_topic(topic):
    return isinstance(topic, str) and re.fullmatch(
        rf'smartspace/{IDENTIFIER}/environment/{IDENTIFIER}/illuminance/v1', topic) is not None

def valid_topics(topics, radar_topics):
    return (0 < len(topics) <= 64 and len(set(topics)) == len(topics)
            and all(t in radar_topics or is_environment_topic(t) for t in topics))
