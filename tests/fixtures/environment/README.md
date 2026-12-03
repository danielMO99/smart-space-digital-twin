# P3.3a — Evidencia exclusivamente sintética

`p33a-combined.synthetic.mqtt.jsonl`: 16 s virtuales; radar a 10 Hz y lux en
0, 2 y 15 s. Caducidad ambiental a 12 s y recuperación a 15 s, con radar
continuo. Contiene 161 informes radar y 3 mensajes ambientales. Datos inventados
para comprobar software, sin significado físico ni prueba de precisión.

Generada con `tests.environment_capture_fixture.make_capture`, JsonlWriter y Recorder.
El generador usa creación exclusiva. No sobrescribir capturas existentes.
Se preservan topic, bytes Base64, orden, flags y tiempos; formato capture v1.
