import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from runner import SessionGateway, prepare_data
import runner


class GatewayTests(unittest.IsolatedAsyncioTestCase):
    async def test_requires_session_and_preserves_query(self):
        received, sent = [], []
        async def app(scope, receive, send):
            received.append(scope)
        async def send(message):
            sent.append(message)
        gateway = SessionGateway(app, "a" * 32)
        await gateway({"type": "http", "path": "/api/health"}, None, send)
        self.assertEqual(sent[0]["status"], 403)
        self.assertFalse(received)
        await gateway({"type": "http", "path": "/session/" + "a"*32 + "/api/camera/status", "query_string": b"path=example"}, None, send)
        self.assertEqual(received[0]["path"], "/api/camera/status")
        self.assertEqual(received[0]["query_string"], b"path=example")

    async def test_rejects_prefix_collision_and_websocket(self):
        sent = []
        async def send(message): sent.append(message)
        gateway = SessionGateway(None, "a"*32)
        await gateway({"type": "websocket", "path": "/session/" + "a"*33 + "/ws/events"}, None, send)
        self.assertEqual(sent[0]["type"], "websocket.close")


class MigrationTests(unittest.TestCase):
    def test_migration_never_overwrites_existing_or_original_settings(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, clear=False):
            root = Path(temp)
            original = root / "legacy" / "MIRIA"
            original.mkdir(parents=True)
            (original/"joystick.json").write_text('{"enabled":true}')
            os.environ["LOCALAPPDATA"] = str(root/"legacy")
            prepare_data(root/"desktop")
            target = root/"desktop/settings/joystick.json"
            self.assertEqual(target.read_text(), '{"enabled":true}')
            target.write_text('{"enabled":false}')
            prepare_data(root/"desktop")
            self.assertEqual(target.read_text(), '{"enabled":false}')
            self.assertEqual((original/"joystick.json").read_text(), '{"enabled":true}')


class CameraRuntimeTests(unittest.TestCase):
    def test_package_sdk_overrides_system_mvs_without_changing_system_environment(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'PATH':'original'}), \
                patch.object(runner, '_DLL_DIRECTORIES', []), patch.object(os, 'add_dll_directory') as add:
            root = Path(temp)
            sdk = root/'camera/runtime'
            sdk.mkdir(parents=True)
            (sdk/'MvCameraControl.dll').write_bytes(b'test')
            runner.configure_packaged_camera(root)
            self.assertEqual(os.environ['MVS_CAMERA_CONTROL_DLL'],str(sdk/'MvCameraControl.dll'))
            self.assertEqual(os.environ['PATH'],str(sdk)+os.pathsep+'original')
            add.assert_called_once_with(str(sdk))

    def test_source_checkout_preserves_explicit_sdk_override(self):
        with tempfile.TemporaryDirectory() as temp, patch.dict(os.environ, {'MVS_CAMERA_CONTROL_DLL':'custom-sdk'}):
            runner.configure_packaged_camera(Path(temp))
            self.assertEqual(os.environ['MVS_CAMERA_CONTROL_DLL'],'custom-sdk')


if __name__ == "__main__":
    unittest.main()
