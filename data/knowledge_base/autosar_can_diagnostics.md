# AUTOSAR & CAN-FD Diagnostics Specification

## UDS Diagnostic Session and Service 0x27 SecurityAccess
Unlocking an extended programming or engineering session via UDS Service 0x27 SecurityAccess requires an asymmetric seed-key cryptographic challenge. After 3 consecutive invalid key attempts, the ECU must enforce a 10-second anti-brute-force delay timer before accepting new seeds.

## CAN-FD Bus-Off Recovery Strategy
When the Transmit Error Counter (TEC) reaches 256 and the CAN-FD controller enters the bus-off state, the node must execute 3 fast recovery attempts at 50 ms intervals. If recovery fails, the node switches to 1000 ms slow recovery intervals and logs a bus-off DTC.

## SecOC Onboard Authenticated Communication
Actuator command frames and chassis control messages must implement AUTOSAR SecOC using CMAC-AES128 truncated message authentication codes paired with a monotonic freshness value counter to defeat spoofing and replay attacks.

## DTC Debouncing and Aging Lifecycle
Diagnostic Trouble Codes (DTCs) must apply counter-based debouncing before confirming persistent faults to filter transient glitches. Confirmed DTCs reported via UDS Service 0x19 clear automatically from active fault memory after 40 consecutive fault-free driving cycles.

## DoIP OTA Firmware Signature and A-B Rollback
Over-the-air firmware packages delivered via Diagnostics over IP (DoIP) must pass Ed25519 or RSA-3072 digital signature verification prior to flashing. ECUs must maintain dual-bank A/B partitions with automatic rollback if post-flash boot healthchecks fail.

## Calibration Dataset Checksum Integrity
XCP and parameter calibration datasets stored in non-volatile flash memory must pass a startup CRC32 integrity checksum validation before the ECU enables closed-loop actuation control. Corrupted calibration blocks must hold the controller in limp-home mode.
