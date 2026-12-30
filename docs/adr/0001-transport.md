# 0001 · Keep one bidirectional connection per rover

[Decision index](README.md) · [Full original record](01-architecture.md)

## Week 1, ADR 1 · Robot transport

> Use WebSockets with JSON for the simulated fleet. At 20 connections and 166 steady msg/s, the gateway can serve the bidirectional link with one socket per robot and a small per-session state record. FastAPI supports the gateway directly and browser tooling can inspect JSON messages.
>
> MQTT offers broker-side routing and delivery QoS, which is useful for fan-out at a larger fleet size. The baseline has one gateway consumer, so a broker adds an operational dependency for little benefit. gRPC bidirectional streaming adds schema tooling and binary encoding, with browser access typically going through an intermediary. All three options considered here use TCP, so loss can temporarily delay subsequent messages on a connection. Track application-level timing and validate the latency budget under impairment.

## Implementation through v1.0.0

The [gateway](../../app/gateway/link.py) accepts the same v1 JSON envelope from the [Python simulator](../../simulator/resilience.py) and the [Java client](../../clients/java/README.md). The Java reference advertises a smaller command set. A slow TCP frame can still delay later frames on that connection.

[Contract tests](../../tests/test_link_contract.py) and [Java acceptance](../../scripts/verify_java.py).
