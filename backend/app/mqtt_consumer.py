"""Instance MQTT adapter. Measurement state belongs to RadarNormalizer."""
import json
import os
from .acquisition_diagnostics import AcquisitionDiagnostics, DiagnosticPolicy
import time
import paho.mqtt.client as mqtt
from .radar_normalizer import RadarNormalizer
from .frame_acquisition import FrameAcquisition
from mqtt_capture.frames import FRAME_TOPIC
from .environment import ingest as ingest_environment
BROKER='192.168.1.200'
PORT=1883
TOPIC='smartspace/esp32/sensor/#'
class MQTTConsumer:
    def __init__(self, normalizer=None, *, mode="legacy", environment=None):
        if mode not in ("legacy", "frames"):
            raise ValueError("Acquisition mode must be legacy or frames")
        self.mode = mode
        self.environment = environment
        self.environment_live = True
        self.on_frame = None
        self.on_occupancy_status = None
        self.normalizer=normalizer or (FrameAcquisition() if mode == "frames" else RadarNormalizer())
        self.callback_errors=0
        self.normalizer.transport(False)
        self.diagnostics = AcquisitionDiagnostics(self.normalizer, mode=mode,
            policy=DiagnosticPolicy(**json.loads(os.getenv("SMARTSPACE_DIAGNOSTICS_CONFIG", "{}"))))
    def on_connect(self, client, userdata, flags, reason_code, properties):
        self.normalizer.transport(reason_code==0)
        self.diagnostics.connection_changed()
        if self.on_occupancy_status is not None:
            self.on_occupancy_status('unavailable' if reason_code == 0 else 'disconnected')
        if self.environment is not None and self.environment_live:
            self.environment.transport(reason_code == 0)
        if reason_code==0:
            client.subscribe(FRAME_TOPIC if self.mode == "frames" else TOPIC)
            if self.environment is not None:
                for topic in self.environment.topics:
                    client.subscribe(topic, qos=1)
    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        if self.environment is not None and self.environment_live:
            self.environment.transport(False)
        self.normalizer.transport(False)
        self.diagnostics.connection_changed()
        if self.on_occupancy_status is not None:
            self.on_occupancy_status('disconnected')
    def on_message(self, client, userdata, msg):
        if isinstance(getattr(msg, 'topic', None), str) and '/environment/' in msg.topic:
            if self.environment is None:
                return 'unauthorized'
            if not self.environment_live:
                return 'replay_observed'
            try:
                return ingest_environment(self.environment, msg.topic, msg.payload,
                    retain=msg.retain, dup=getattr(msg, 'dup', False))
            except Exception:
                # Contain adapter failures within the environmental channel.
                with self.environment.lock:
                    sensor_id = self.environment.by_topic.get(msg.topic)
                    if sensor_id is not None:
                        self.environment.reject(sensor_id, 'callback_errors', 'adapter_error')
                return 'environment_callback_error'
        try:
            with self.normalizer.lock:
                outcome = self.normalizer.ingest(msg.topic,msg.payload,msg.retain)
                self.diagnostics.observe(outcome)
                if outcome == 'invalid' and self.on_occupancy_status is not None:
                    self.on_occupancy_status('invalid')
                if self.mode == "frames" and outcome == "accepted" and self.on_frame is not None:
                    self.on_frame(self.normalizer.snapshot())
                return outcome
        except Exception:
            self.callback_errors+=1
            self.normalizer.transport(False)
            if self.on_occupancy_status is not None:
                self.on_occupancy_status('disconnected')
            return 'callback_error'
    def build_frame(self): return self.normalizer.snapshot()
def main():
    consumer=MQTTConsumer()
    client=mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect,client.on_message=consumer.on_connect,consumer.on_message
    client.on_disconnect=consumer.on_disconnect
    client.connect(BROKER,PORT,60)
    client.loop_start()
    try:
        while True:
            time.sleep(1)
            print(json.dumps(consumer.build_frame()))
    except KeyboardInterrupt: pass
    finally:
        client.disconnect()
        client.loop_stop()
if __name__=='__main__': main()
