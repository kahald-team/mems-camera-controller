from __future__ import annotations
from collections import deque
import secrets
import threading
import time
import numpy as np


def signed_delta(a, b):
    return ((int(a)-int(b)+2**31) % 2**32)-2**31


class StageHistoryUnavailable(RuntimeError):
    """Temporarily missing time coverage, distinct from invalid mechanics/protocol."""
    def __init__(self, message, **details):
        super().__init__(message)
        self.details = details


class StageLink:
    """Protocol v2, synchronized step telemetry. Steps are not encoder feedback."""
    def __init__(self, send):
        self.send = send
        self.cv = threading.Condition(threading.RLock())
        self.reset()

    def reset(self):
        with self.cv:
            self.stop_generation = getattr(self,"stop_generation",0)+1
            self.version = None
            self.capabilities = set()
            self.sync = None
            self.clock_rate = 1.0  # device microseconds per host microsecond
            self.sync_pending = {}
            self.last_sync_request = 0.0
            self.last_sync_nonce = None
            self.history = deque(maxlen=512)
            self.latest = None
            self.session = 0
            self.sequence = 0
            self.owner = None
            self.pending = {}
            self.last_velocity_context = None
            self.arm_pending_until = 0.0
            self.stop_pending = False
            self.stop_acknowledged = False
            self.error = None
            self.motion_generation = getattr(self,'motion_generation',0)+1
            self.cv.notify_all()

    def consume(self, line, received=None):
        if not line.startswith("@"):
            return False
        received = time.monotonic() if received is None else received
        words = line.split()
        try:
            with self.cv:
                if words[0] == "@HELLO":
                    self.version = int(words[1])
                    self.capabilities = set(words[4:])
                    if self.session:
                        self.error = "Firmware restarted during AUTO"
                        self.session = 0
                elif words[0] == "@SYNC":
                    nonce, device = map(int, words[1:3])
                    sent = self.sync_pending.pop(nonce, None)
                    if sent is not None and received-sent <= .05:
                        midpoint = (sent+received)/2
                        uncertainty = (received-sent)/2 + (self.sync[2] if self.sync is not None else 0)
                        if (self.owner is not None and self.sync is not None
                                and abs(self.host_time(device)-midpoint) > .05+uncertainty):
                            self.error = "Device clock changed during AUTO"
                        else:
                            if self.sync is not None and midpoint-self.sync[1] >= .5:
                                rate = signed_delta(device,self.sync[0])*1e-6/(midpoint-self.sync[1])
                                if not .9 <= rate <= 1.1:
                                    self.error = "Device clock rate is invalid"
                                    return True
                                self.clock_rate = rate
                            self.sync = (device, midpoint, (received-sent)/2)
                            self.last_sync_nonce = nonce
                            for sample in self.history:
                                sample["time"] = self.host_time(sample["tick"])
                            if self.latest is not None and self.latest not in self.history:
                                self.latest["time"] = self.host_time(self.latest["tick"])
                                if received-self.latest["received"] <= .12:
                                    self.history.append(self.latest)
                elif words[:2] == ['@OK','STOP']:
                    self.stop_acknowledged = True
                elif words[0] == "@ACK":
                    session, sequence = map(int, words[1:3])
                    if session == self.session:
                        self.pending.pop(sequence, None)
                elif words[0] == "@ERR":
                    self.error = line
                    if line == '@ERR REJECTED':
                        state=self.latest
                        self.error += (f"; host_session={self.session}, host_sequence={self.sequence}, "
                            f"pending={list(self.pending)}, "
                            f"firmware_mode={None if state is None else state['mode']}, "
                            f"firmware_session={None if state is None else state['session']}, "
                            f"firmware_velocity={None if state is None else state['velocity'].tolist()}, "
                            f"firmware_homed={None if state is None else state['homed']}, "
                            f"telemetry_age_s={None if state is None else received-state['received']}, "
                            f"last_velocity={self.last_velocity_context}")
                elif words[0] == "@STATE":
                    if len(words) != 21:
                        raise ValueError("Invalid STATE field count")
                    tick, session, sequence, mode, homed = map(int,words[1:6])
                    steps = np.array(words[6:9], dtype=np.int64)
                    velocity = np.array(words[9:12], dtype=float)
                    scale = np.array(words[12:15], dtype=float)
                    limits = np.array(words[15:18], dtype=float)
                    if not np.isfinite(np.r_[velocity,scale,limits]).all() or np.any(scale<=0):
                        raise ValueError("Invalid STATE values")
                    sample = {"tick":tick, "received":received, "time":self.host_time(tick),
                              "session":session, "sequence":sequence, "mode":mode, "homed":homed,
                              "steps":steps, "position":steps/scale, "velocity":velocity,
                              "steps_per_mm":scale, "limits":limits, "fault":int(words[18]),
                              "max_isr_cycles":int(words[19]), "tx_drops":int(words[20])}
                    if self.owner is None and self.latest is not None and not np.array_equal(steps,self.latest['steps']):
                        self.motion_generation+=1
                    self.latest = sample
                    if self.stop_pending and self.stop_acknowledged and mode==0 and session==0 and np.all(velocity==0):
                        self.stop_pending=False
                    if self.session and session==self.session and mode==2:
                        self.arm_pending_until = 0
                    if sample["time"] is not None:
                        if self.history and sample["time"] < self.history[-1]["time"]:
                            self.history.clear()
                        elif self.history and sample["time"] == self.history[-1]["time"]:
                            # Repeated STATE for the same tick refreshes the sample.
                            # Keep earlier telemetry needed by delayed camera frames.
                            self.history.pop()
                        self.history.append(sample)
                    if self.session and received>self.arm_pending_until and (session != self.session or mode != 2):
                        self.error = (f"AUTO session ended; firmware fault={sample['fault']}; "
                                      f"last_velocity={self.last_velocity_context}; "
                                      f"pending={list(self.pending)}; firmware_sequence={sequence}; "
                                      f"tx_drops={sample['tx_drops']}")
                self.cv.notify_all()
        except (ValueError, IndexError) as exc:
            with self.cv:
                self.error = f"Malformed firmware telemetry: {exc}"
        return True

    def host_time(self, tick):
        if self.sync is None:
            return None
        return self.sync[1] + signed_delta(tick,self.sync[0])*1e-6/self.clock_rate

    def synchronize(self, require_motion_units=True):
        self.send("HELLO")
        for _ in range(3):
            nonce = self.request_sync()
            with self.cv:
                self.cv.wait_for(lambda: nonce not in self.sync_pending, timeout=.15)
                if self.last_sync_nonce == nonce and self.version == 2:
                    missing = {"VEL_MM_S", "STATE_MM"}-self.capabilities
                    if require_motion_units and missing:
                        raise RuntimeError(
                            "Firmware does not declare the required unit contract: "
                            + ", ".join(sorted(missing))
                        )
                    if self.cv.wait_for(lambda: bool(self.history), timeout=.20):
                        return
                    raise RuntimeError("Firmware clock synchronized but no fresh STATE telemetry arrived")
        raise RuntimeError("Firmware v2 clock synchronization unavailable; check firmware and USB")

    def request_sync(self):
        with self.cv:
            now = time.monotonic()
            self.sync_pending = {k:v for k,v in self.sync_pending.items() if now-v<.15}
            nonce = secrets.randbits(31)
            self.last_sync_request = now
            self.sync_pending[nonce] = now
            self.send(f"SYNC {nonce}")
            return nonce

    def sample_at(self, timestamp, max_age=.12):
        with self.cv:
            samples = list(self.history)
            if not samples:
                raise StageHistoryUnavailable("No synchronized stage telemetry",
                                              requested_host_time=timestamp, sample_count=0)
            for left, right in zip(samples, samples[1:]):
                if left["time"] <= timestamp <= right["time"]:
                    span = right["time"]-left["time"]
                    if left["homed"] != right["homed"] or np.any(left["steps_per_mm"] != right["steps_per_mm"]):
                        raise RuntimeError("Stage telemetry discontinuity")
                    if span > max_age:
                        raise StageHistoryUnavailable("Stage telemetry gap exceeds interpolation budget",
                                                      requested_host_time=timestamp, gap_s=span,
                                                      max_age_s=max_age, sample_count=len(samples))
                    alpha = (timestamp-left["time"])/span
                    return left["position"]*(1-alpha)+right["position"]*alpha
            nearest = samples[-1] if timestamp>=samples[-1]["time"] else samples[0]
            dt = timestamp-nearest["time"]
            if abs(dt) > max_age:
                raise StageHistoryUnavailable("Stage timestamp outside available history",
                    requested_host_time=timestamp, nearest_host_time=nearest["time"],
                    extrapolation_s=dt, max_age_s=max_age, clock_rate=self.clock_rate,
                    first_host_time=samples[0]["time"], last_host_time=samples[-1]["time"],
                    last_received=samples[-1]["received"], sample_count=len(samples))
            return nearest["position"]+nearest["velocity"]*dt

    def arm(self, expected_generation=None, wait_for_confirmation=False):
        with self.cv:
            if expected_generation is not None and self.stop_generation != expected_generation:
                raise RuntimeError("STOP invalidated this tracking run")
            if wait_for_confirmation and self.stop_pending:
                if not self.cv.wait_for(lambda: not self.stop_pending or self.error, timeout=.15):
                    raise RuntimeError('STOP confirmation timeout; ARM not sent')
                if self.error:raise RuntimeError(f'STOP confirmation failed: {self.error}; ARM not sent')
            state = self.latest
            if self.owner is not None or self.version != 2 or self.sync is None:
                raise RuntimeError("Stage is owned or protocol is not ready")
            missing = {"VEL_MM_S", "STATE_MM"}-self.capabilities
            if missing:
                raise RuntimeError(
                    "Firmware does not declare the required unit contract: "
                    + ", ".join(sorted(missing))
                )
            if time.monotonic()-self.sync[1] > 60:
                raise RuntimeError("Clock synchronization expired; restart observation")
            if state is None or time.monotonic()-state["received"] > .12:
                raise RuntimeError("Stage telemetry is stale; wait for fresh STM32 status before AUTO")
            if state["homed"] != 7:
                raise RuntimeError("HOME XYZ is required before AUTO: some axes are not homed")
            if state["mode"] != 0:
                raise RuntimeError(f"Stage is not idle (mode={state['mode']}, fault={state.get('fault', 0)}); STOP ALL and wait for idle before AUTO")
            if state.get('fault',0) or np.any(state['velocity']!=0) or np.any(state['limits']<=0):
                raise RuntimeError('Stage not ready for ARM: fault, residual velocity or invalid travel limits; no ARM sent')
            self.owner = object()
            self.session = secrets.randbits(31) or 1
            self.sequence = 0
            self.last_velocity_context = None
            self.pending.clear()
            self.error = None
            self.arm_pending_until = time.monotonic()+.15
            token = self.owner
            self.send(f"ARM {self.session}", owner=token)
            if wait_for_confirmation:
                confirmed=self.cv.wait_for(lambda: self.error is not None or self.owner is not token or
                    (self.latest is not None and self.latest['mode']==2 and self.latest['session']==self.session),timeout=.15)
                if not confirmed or self.error or self.owner is not token:
                    detail=self.error or ('ownership changed' if self.owner is not token else 'no matching AUTO telemetry within 150 ms')
                    self.stop()
                    raise RuntimeError(f'ARM confirmation failed: {detail}; no velocity command sent')
            return token

    def velocity(self, values, expires, token):
        with self.cv:
            if token is not self.owner or not self.session or self.error:
                raise RuntimeError(self.error or "AUTO ownership lost")
            now = time.monotonic()
            if now-self.sync[1]>60:
                raise RuntimeError("Clock synchronization expired")
            if self.pending and now-min(self.pending.values())>.15:
                oldest=min(self.pending,key=self.pending.get)
                telemetry_age=None if self.latest is None else round(now-self.latest['received'],4)
                raise RuntimeError(f"Velocity ACK timeout: session={self.session}, sequence={oldest}, "
                                   f"age_s={now-self.pending[oldest]:.4f}, pending={len(self.pending)}, "
                                   f"telemetry_age_s={telemetry_age}")
            self.sequence += 1
            sequence = self.sequence
            deadline = (self.sync[0]+round((expires-self.sync[1])*1e6*self.clock_rate))%2**32
            previous_sent=None if self.last_velocity_context is None else self.last_velocity_context['sent_at']
            self.last_velocity_context = dict(session=self.session,sequence=sequence,
                send_gap_s=None if previous_sent is None else now-previous_sent,
                sent_at=now,deadline_tick=deadline,host_ttl_s=expires-now,
                sync_age_s=now-self.sync[1],clock_rate=self.clock_rate,
                telemetry_age_s=None if self.latest is None else now-self.latest['received'],
                deadline_from_state_s=None if self.latest is None else signed_delta(deadline,self.latest['tick'])*1e-6)
            self.pending[sequence] = now  # Register before TX; ACK can arrive immediately.
            self.send(f"VEL {self.session} {sequence} {deadline} "+" ".join(f"{v:.7f}" for v in values), owner=token)
            self.last_velocity_context['send_duration_s']=time.monotonic()-now
            return sequence

    def stop(self):
        with self.cv:
            self.stop_pending=True
            self.stop_acknowledged=False
        try:
            self.send("STOP ALL")
        finally:
            with self.cv:
                self.session = 0
                self.owner = None
                self.pending.clear()

    def status(self):
        with self.cv:
            state = self.latest
            return {"version":self.version, "synchronized":self.sync is not None,
                    "capabilities":sorted(self.capabilities),
                    "clock_uncertainty_s":self.sync[2] if self.sync else None,
                    "clock_rate":self.clock_rate,
                    "owned":self.owner is not None, "error":self.error,
                    "telemetry":None if state is None else {k:v.tolist() if isinstance(v,np.ndarray) else v for k,v in state.items()}}
