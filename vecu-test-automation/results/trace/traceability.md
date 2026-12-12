# Traceability matrix

| Requirement | Title | Unit | SIL | HIL | Status | Tests |
|---|---|---|---|---|---|---|
| REQ-CC-001 | Engage when every condition is met | pass | pass | - | covered | 2 |
| REQ-CC-002 | Never engage when one condition is missing | pass | pass | - | covered | 7 |
| REQ-CC-003 | Set speed limits | pass | pass | - | covered | 11 |
| REQ-CC-004 | Reach and hold the set speed | - | pass | - | covered | 4 |
| REQ-CC-005 | Brake cancels cruise | pass | pass | - | covered | 3 |
| REQ-CC-006 | No re-engage after a brake cancel | pass | pass | - | covered | 2 |
| REQ-CC-007 | Leaving drive switches cruise off | pass | pass | - | covered | 5 |
| REQ-CC-008 | Body status timeout | pass | pass | - | covered | 2 |
| REQ-CC-009 | Speed signal timeout | pass | pass | missing | partly covered | 2 |
| REQ-CC-010 | Corrupted speed frames | pass | pass | - | covered | 2 |
| REQ-CC-011 | Implausible speed jump | pass | pass | - | covered | 8 |
| REQ-CC-012 | Leaving FAULT | pass | pass | - | covered | 3 |
| REQ-CC-013 | Hold speed uphill | - | pass | - | covered | 3 |
| REQ-CC-014 | Slow down with the brake | - | pass | - | covered | 2 |
| REQ-CC-015 | Actuator command timing | - | pass | missing | partly covered | 1 |
| REQ-CC-016 | Protected actuator command | - | pass | - | covered | 1 |
| REQ-CC-017 | Start-up | - | - | missing | not tested | 0 |
| REQ-CC-018 | Bumpless engage | pass | - | - | covered | 1 |
| REQ-CC-019 | No integral windup | pass | - | - | covered | 1 |

Tests without a requirement: 3
- lab1_xil.test_ladder::test_b2b_catches_an_unsynced_change
- lab3_scenarios.test_bus_contract::test_every_frame_is_in_the_dbc
- lab4_coverage.test_gap_closers::test_pid_survives_zero_dt
