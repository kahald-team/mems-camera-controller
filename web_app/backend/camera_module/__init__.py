"""
Camera Utilities Module - Refactored Version
Thread-safe camera operations for HIK Vision cameras
"""

# Try to import camera components, handle missing DLL gracefully
_MVS_AVAILABLE = False
Camera = None
CameraConfig = None
CameraException = None
CameraNotOpenError = None
CameraGrabError = None

try:
    from .core.camera import Camera
    from .config.camera_config import CameraConfig
    from .core.exceptions import CameraException, CameraNotOpenError, CameraGrabError
    _MVS_AVAILABLE = True
except (FileNotFoundError, OSError) as e:
    print(f"⚠️ MVS Camera SDK not available: {e}")
    print("   Camera functions will use MOCK mode.")
    _MVS_AVAILABLE = False

__all__ = [
    'Camera',
    'CameraConfig',
    'CameraException',
    'CameraNotOpenError',
    'CameraGrabError',
    '_MVS_AVAILABLE'
]

__version__ = '2.0.0'
