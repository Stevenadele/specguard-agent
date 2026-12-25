# ISO 26262 Functional Safety Engineering Standard

## ASIL Decomposition and Independence
Decomposing an ASIL-D safety goal into redundant ASIL-B(D) plus ASIL-B(D) elements requires documented independence analysis demonstrating freedom from common-cause failures, shared power rails, and identical systematic software bugs.

## Watchdog and Alive Supervision
Safety-critical periodic tasks executing braking, steering, or torque arbitration must report alive checkpoints every 20 ms to an external hardware watchdog timer. Any missed checkpoint window must trigger a controlled hardware reset into a safe degraded state.

## End-to-End Communication Protection
Safety-related signals transmitted over CAN-FD or Automotive Ethernet must apply E2E Profile 5 protection containing a CRC checksum and a rolling sequence counter. Receivers must reject corrupted, duplicated, or frozen frames and raise a communication fault flag.

## Freedom from Interference and Memory Partitioning
Mixed-criticality SoCs or MCUs hosting both QM infotainment/logging software and ASIL control components must enforce hardware Memory Protection Unit (MPU) spatial partitioning and worst-case execution time (WCET) CPU budget quotas.

## Fault Tolerant Time Interval and Safe State
Critical faults affecting object perception, path planning, or braking actuation must be detected, debounced, and transitioned to a documented safe state within a Fault Tolerant Time Interval (FTTI) of 150 ms or less.

## Hardware-Software Interface Verification
The Hardware-Software Interface (HSI) specification covering register maps, interrupt priority assignments, pin multiplexing, and ADC voltage scaling ranges requires joint hardware and software engineering sign-off prior to B-sample freeze.

## Fault Injection and Safety Case Evidence
Prior to external functional safety assessment, teams must execute automated fault injection campaigns simulating bit-flips, corrupted CAN frames, stuck signals, and bus timeouts. Traceable pass reports form mandatory evidence in the safety case.
