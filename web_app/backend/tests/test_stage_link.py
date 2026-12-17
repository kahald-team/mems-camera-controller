import unittest
import time
import numpy as np
from app.control.stage_link import StageLink, signed_delta
from camera_module.core.frame_buffer import FrameBuffer


def state_line(tick=100000, session=0, seq=0, mode=0, x=25600):
    return f"@STATE {tick} {session} {seq} {mode} 7 {x} 25600 25600 .1 0 0 25600 25600 25600 60 30 25 0 100 0"


class StageLinkTests(unittest.TestCase):
    def test_clock_rate_compensates_drift_and_velocity_deadline(self):
        link=StageLink(lambda command,**kwargs: None)
        link.sync=(1000000,10.0,0)
        link.sync_pending[42]=11.0
        link.consume("@SYNC 42 2020000",received=11.0)
        self.assertAlmostEqual(link.clock_rate,1.02)
        self.assertAlmostEqual(link.host_time(3040000),12.0)
        link.owner=object();link.session=7
        commands=[];link.send=lambda command,**kwargs: commands.append(command)
        from unittest.mock import patch
        with patch("app.control.stage_link.time.monotonic",return_value=11.0):
            link.velocity([0,0,0],11.15,link.owner)
        self.assertEqual(int(commands[0].split()[3]),2173000)

    def test_sync_clock_check_accounts_for_both_usb_round_trip_uncertainties(self):
        def synchronized_link():
            link=StageLink(lambda command,**kwargs: None)
            link.sync=(1000000,10.0,.015)
            link.owner=object()
            link.sync_pending[42]=11.0
            return link
        delayed=synchronized_link()
        delayed.consume("@SYNC 42 2080000",received=11.03)
        self.assertIsNone(delayed.error)
        jumped=synchronized_link()
        jumped.consume("@SYNC 42 2130000",received=11.03)
        self.assertEqual(jumped.error,"Device clock changed during AUTO")

    def setUp(self):
        self.sent=[];self.link=StageLink(lambda cmd,**kw:self.sent.append(cmd))
        self.now=time.monotonic();self.link.version=2;self.link.capabilities={"VEL_MM_S","STATE_MM"};self.link.sync=(100000,self.now,.001)
        # ARM now requires an idle stage with zero residual velocity.
        # Individual history tests can still supply moving telemetry explicitly.
        self.link.consume(state_line().replace(" .1 0 0 ", " 0 0 0 "),self.now)

    def test_arm_ignores_inflight_idle_state(self):
        token=self.link.arm();self.link.consume(state_line(tick=101000),self.now+.001)
        self.assertIsNone(self.link.error)
        self.link.velocity([0,0,0],time.monotonic()+.1,token)
        self.link.consume(state_line(tick=110000,session=self.link.session,mode=2),self.now+.01)
        self.assertIsNone(self.link.error)
        self.link.consume(state_line(tick=150000),self.now+.05)
        self.assertIn("session ended",self.link.error)

    def test_arm_confirmation_blocks_velocity_on_rejection(self):
        def reject(cmd,**kwargs):
            self.sent.append(cmd)
            if cmd.startswith('ARM '):self.link.consume('@ERR REJECTED')
        self.link.send=reject
        with self.assertRaisesRegex(RuntimeError,'ARM confirmation failed'):
            self.link.arm(wait_for_confirmation=True)
        self.assertFalse(any(cmd.startswith('VEL ') for cmd in self.sent))
        self.assertIn('STOP ALL',self.sent)
        self.assertIsNone(self.link.owner)

    def test_arm_confirmation_requires_matching_session(self):
        def confirm(cmd,**kwargs):
            self.sent.append(cmd)
            if cmd.startswith('ARM '):
                self.link.consume(state_line(tick=101000,session=int(cmd.split()[1]),mode=2))
        self.link.send=confirm
        token=self.link.arm(wait_for_confirmation=True)
        self.assertIs(token,self.link.owner)
        self.assertEqual(self.link.latest['mode'],2)

    def test_rearm_requires_stop_ack_and_idle_telemetry(self):
        self.link.stop()
        self.link.consume(state_line(tick=101000))
        with self.assertRaisesRegex(RuntimeError,'STOP confirmation timeout'):
            self.link.arm(wait_for_confirmation=True)
        self.assertFalse(any(cmd.startswith('ARM ') for cmd in self.sent))
        self.link.consume('@OK STOP')
        self.assertTrue(self.link.stop_pending)
        self.link.consume(state_line(tick=102000).replace(" .1 0 0 "," 0 0 0 "))
        self.assertFalse(self.link.stop_pending)

    def test_ack_registered_before_write(self):
        token=self.link.arm()
        def ack(cmd,**kwargs):
            words=cmd.split()
            if words[0]=="VEL":self.link.consume(f"@ACK {words[1]} {words[2]}")
        self.link.send=ack
        self.link.velocity([0,0,0],time.monotonic()+.1,token)
        self.assertFalse(self.link.pending)

    def test_timeout_no_repeating_old_setpoint(self):
        token=self.link.arm();self.link.pending[1]=time.monotonic()-.2
        with self.assertRaisesRegex(RuntimeError,"ACK timeout"):
            self.link.velocity([.1,0,0],time.monotonic()+.1,token)

    def test_uint32_wrap(self):
        self.assertEqual(signed_delta(20,2**32-10),30)
        self.assertEqual(signed_delta(2**32-10,20),-30)

    def test_history_interpolation_and_stale_rejection(self):
        self.link.consume(state_line(tick=200000,x=51200),self.now+.1)
        self.assertAlmostEqual(self.link.sample_at(self.now+.05)[0],1.5)
        with self.assertRaises(RuntimeError):self.link.sample_at(self.now+1)

    def test_duplicate_state_tick_keeps_history_for_delayed_camera_frame(self):
        self.link.consume(state_line(tick=200000,x=51200),self.now+.1)
        self.link.consume(state_line(tick=300000,x=76800),self.now+.2)
        self.link.consume(state_line(tick=300000,x=76800),self.now+.2)
        self.assertAlmostEqual(self.link.sample_at(self.now+.05)[0],1.5)

    def test_malformed_telemetry_latches_error(self):
        self.link.consume("@STATE 2 3")
        self.assertIn("Malformed",self.link.error)

    def test_stop_generation_prevents_late_arm(self):
        generation=self.link.stop_generation
        self.link.stop_generation+=1
        with self.assertRaisesRegex(RuntimeError,"STOP invalidated"):
            self.link.arm(generation)

    def test_sync_requires_new_nonce_response(self):
        with self.assertRaisesRegex(RuntimeError,"synchronization unavailable"):
            self.link.synchronize()

    def test_sync_waits_for_first_synchronized_state(self):
        link=StageLink(lambda command,**kwargs: None)
        def send(command,**kwargs):
            words=command.split()
            if words[0]=="HELLO":link.consume("@HELLO 2 STM32F401RCT6 VELOCITY USB_CDC VEL_MM_S STATE_MM")
            elif words[0]=="SYNC":link.consume(f"@SYNC {words[1]} 100000")
        link.send=send
        with self.assertRaisesRegex(RuntimeError,"no fresh STATE"):
            link.synchronize()

    def test_sync_rejects_firmware_without_unit_contract(self):
        link=StageLink(lambda command,**kwargs: None)
        def send(command,**kwargs):
            words=command.split()
            if words[0]=="HELLO":link.consume("@HELLO 2 STM32F401RCT6 VELOCITY USB_CDC")
            elif words[0]=="SYNC":link.consume(f"@SYNC {words[1]} 100000")
        link.send=send
        with self.assertRaisesRegex(RuntimeError,"unit contract"):
            link.synchronize()

    def test_observe_sync_allows_legacy_firmware_without_motion(self):
        link=StageLink(lambda command,**kwargs: None)
        def send(command,**kwargs):
            words=command.split()
            if words[0]=="HELLO":link.consume("@HELLO 2 STM32F401RCT6 VELOCITY USB_CDC")
            elif words[0]=="SYNC":
                link.consume(f"@SYNC {words[1]} 100000")
                link.consume(state_line())
        link.send=send
        link.synchronize(require_motion_units=False)
        self.assertNotIn("VEL_MM_S",link.capabilities)


class FrameTests(unittest.TestCase):
    def test_repeated_reads_keep_acquisition_identity(self):
        buffer=FrameBuffer();buffer.update(np.zeros((3,3,3),np.uint8))
        a,b=buffer.packet(),buffer.packet()
        self.assertEqual(a["frame_id"],b["frame_id"])
        self.assertEqual(a["received_at"],b["received_at"])
        buffer.update(np.ones((3,3,3),np.uint8))
        self.assertGreater(buffer.packet()["frame_id"],a["frame_id"])
        buffer.clear();self.assertIsNone(buffer.packet())


if __name__ == "__main__":unittest.main()
