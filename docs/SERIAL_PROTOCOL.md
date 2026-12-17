# MEMS Camera Controller serial protocol

Target: STM32F401RCT6, USB CDC, 115200 baud. Commands are ASCII terminated by newline. Firmware sources are maintained separately from this application repository.

This edition of the application has no automatic tracking and never sends `ARM` or `VEL`; the AUTO sections describe the firmware only.

## Safety and ownership

- Boot state is stopped and not homed. HOME is required before MOVE, MOVETO, RUN, JOG or AUTO.
- `STOP`, `STOP X`, `STOP XY`, `STOP XYZ` and `DISARM` all stop every axis, clear AUTO ownership and invalidate outstanding velocity commands.
- AUTO owns all three axes. Manual/config commands are rejected until STOP/DISARM.
- Joystick is enabled by default for local manual control, but motion still requires the affected axis to be homed.
- AUTO owns all axes while armed. After boot, HOME, STOP/DISARM or AUTO ownership, return all joystick channels to neutral before a new joystick jog is accepted. `JOYSTICK OFF` disables local input explicitly.
- Positions are STEP counts converted by the configured scale; there is no encoder feedback.
- Workspace limits must be positive. The firmware rejects scale × limit combinations that can overflow its position counters.

## Discovery, clock and telemetry

```text
HELLO
SYNC <nonce_uint32>
STATUS ALL
POS ALL
HELP
```

Responses:

```text
@HELLO 2 STM32F401RCT6 VELOCITY USB_CDC VEL_MM_S STATE_MM
@SYNC <nonce> <device_time_us_uint32>
@STATE <time_us> <session> <seq> <mode> <homed_mask> <step_x> <step_y> <step_z> <vx> <vy> <vz> <steps_per_mm_x> <steps_per_mm_y> <steps_per_mm_z> <limit_x> <limit_y> <limit_z> <fault> <max_isr_cycles> <tx_drops>
```

Mode: `0=IDLE`, `1=MANUAL`, `2=AUTO`, `3=HOME`, `4=FAULT`. Homed mask: X=1, Y=2, Z=4. STATE is emitted about 25 Hz. The PC synchronizes clocks before stage compensation; a stale mapping or discontinuity stops AUTO.
`VEL_MM_S` declares that all three `VEL` values are millimetres per second;
`STATE_MM` declares that STATE velocity/scale/limits reconstruct millimetres.
The Python controller refuses AUTO if either capability is absent.

## HOME and manual motion

```text
HOME X
HOME XY
HOME XYZ

MOVE X <relative_mm>
MOVE XY <same_relative_mm>
MOVE X <mm> Y <mm> Z <mm>

MOVETO X <absolute_mm>
MOVETO XY <same_absolute_mm>
MOVETO X <mm> Y <mm> Z <mm>

RUN X <relative_step_count>
RUN XY <same_relative_step_count>
RUN X <steps> Y <steps> Z <steps>

JOG X -1
JOG XY 1
JOG XYZ 0
```

X/Y HOME toward the negative switch and become 0 mm. Z HOME toward the positive switch and becomes its configured maxTravel. HOME backs off until switch release, then clears 2 mm. `JOG ... 0` ramps to zero.

## Configuration

```text
SPEED XYZ 18
SPEED X 18 Y 18 Z 9
ACCEL XYZ 0.5
ACCEL X 0.5 Y 0.5 Z 0.2
MICRO XYZ 256
MOTOR XYZ 200
LEAD XYZ 2
LIMIT X 60
LIMIT Y 30
LIMIT Z 25
JOYSTICK OFF
```

SPEED is mm/min. ACCEL is mm/s². MICRO accepts powers of two from 1 to 256. Changing MOTOR, MICRO or LEAD preserves the displayed millimetre coordinate by rebasing the raw step count, but invalidates HOME: home the affected axis before moving again. Setting the existing value leaves HOME intact. Changing LIMIT preserves both position and HOME when the current coordinate fits the new limit; a smaller limit that excludes the current position is rejected. Defaults are 200 full steps/rev, 256 microsteps, 2 mm/rev, 18 mm/min manual speed, 0.5 mm/s² acceleration, limits X/Y/Z = 60/30/25 mm.

Unlike legacy v1, `LIMIT 0` is rejected. Automatic motion requires finite positive limits.

## Automatic velocity protocol

Only the Python controller should send these commands:

```text
ARM <nonzero_session_uint32>
VEL <session> <strictly_increasing_seq> <device_deadline_us_uint32> <vx_mm_s> <vy_mm_s> <vz_mm_s>
DISARM
```

ARM requires IDLE, HOME XYZ and valid limits. The first VEL must arrive within 300 ms of ARM. Each deadline must be in the future and no more than 300 ms ahead. Duplicate/out-of-order sequence numbers, wrong sessions, stale deadlines and excessive pulse rates are rejected. Accepted commands return:

```text
@ACK <session> <seq>
```

If the command expires, firmware enters FAULT and stops pulses. Continuous VEL updates change demand without resetting the acceleration ramp.

## Errors

```text
@OK
@OK STOP
@ERR REJECTED
@ERR AUTO_OWNS_STAGE
@ERR LINE_TOO_LONG
```

The parser is bounded and nonblocking. Serial, SPI, string allocation and logging do not run inside the pulse ISR.
