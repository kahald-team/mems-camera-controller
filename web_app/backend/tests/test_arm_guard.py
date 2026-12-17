import unittest,time
from unittest.mock import Mock
from app.control.stage_link import StageLink

class ArmGuardTests(unittest.TestCase):
    def test_nonzero_velocity_fault_and_invalid_limits_prevent_arm(self):
        for velocity,fault,limit in [('0.001',0,60),('0',1,60),('0',0,0)]:
            sender=Mock();link=StageLink(sender);now=time.monotonic()
            link.version=2;link.capabilities={'VEL_MM_S','STATE_MM'};link.sync=(1000000,now,0)
            link.consume(f'@STATE 1000000 0 0 0 7 25600 25600 25600 {velocity} 0 0 25600 25600 25600 {limit} 30 25 {fault} 100 0',now)
            with self.assertRaisesRegex(RuntimeError,'no ARM sent'):link.arm(wait_for_confirmation=True)
            sender.assert_not_called()

    def test_firmware_rejection_keeps_command_and_reason(self):
        link=StageLink(Mock())
        error='@ERR ARM_REJECTED session=123 reason=BUSY mode=0 fault=0'
        link.consume(error)
        self.assertEqual(link.error,error)
        link.consume('@ERR VEL_REJECTED')
        self.assertEqual(link.error,'@ERR VEL_REJECTED')
