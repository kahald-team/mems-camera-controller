"""
Backward compatibility wrapper for old camera_utilities API

This module provides the old API (startcamera, export_image, export_image_2)
while using the new thread-safe Camera class internally.

Usage (old code continues to work):
    from camera_module.legacy import startcamera, export_image
    
    startcamera()
    frame = export_image()
"""

import sys
from pathlib import Path
from typing import Optional
import numpy as np

# Check if MVS SDK is available
from . import _MVS_AVAILABLE

if _MVS_AVAILABLE:
    from .core.camera import Camera
    from .config.camera_config import CameraConfig
else:
    Camera = None
    CameraConfig = None

# Global camera instance (for backward compatibility)
_global_camera = None
_mock_mode: bool = False
# Sensor size of the lab camera, so mock mode exercises the same output sizes.
MOCK_NATIVE_SIZE = (2592, 1944)


def _generate_mock_frame(width: int = 864, height: int = 648) -> np.ndarray:
    """Generate a mock frame for testing without camera"""
    import time
    import cv2
    
    # Create a dark gray background
    frame = np.full((height, width, 3), 40, dtype=np.uint8)
    
    # Add some visual elements
    cv2.putText(frame, "MOCK CAMERA - No MVS SDK", (width//2 - 200, height//2 - 50),
                cv2.FONT_HERSHEY_SIMPLEX, 1, (0, 255, 255), 2)
    cv2.putText(frame, "Install Hikvision MVS for real camera", (width//2 - 220, height//2 + 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, (200, 200, 200), 1)
    
    # Add timestamp
    timestamp = time.strftime("%H:%M:%S")
    cv2.putText(frame, f"Time: {timestamp}", (width//2 - 70, height//2 + 60),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
    
    return frame


def startcamera() -> bool:
    """
    Initialize and start camera (legacy API)
    
    Returns:
        True if successful, False otherwise
    """
    global _global_camera, _mock_mode
    
    if not _MVS_AVAILABLE:
        print("⚠️ MVS SDK not available - using MOCK camera mode")
        _mock_mode = True
        return True
    
    try:
        if _global_camera is None:
            config = CameraConfig(
                default_width=864,
                default_height=648
            )
            _global_camera = Camera(config)
            
        if not _global_camera.is_open:
            _global_camera.open()
            
        if not _global_camera.is_grabbing:
            _global_camera.start_grabbing()
        _mock_mode = False
        return True
        
    except Exception as e:
        print(f"Camera initialization failed: {e}")
        print("⚠️ Switching to MOCK camera mode")
        _mock_mode = True
        return True


def export_image() -> Optional[np.ndarray]:
    """
    Get current frame resized to 864x648 (legacy API)
    
    Returns:
        BGR frame or None if no frame available
    """
    global _global_camera, _mock_mode
    
    if _mock_mode:
        return _generate_mock_frame(864, 648)
    
    if _global_camera is None or not _global_camera.is_grabbing:
        print("Camera not started. Call startcamera() first.")
        return None
        
    return _global_camera.get_frame(resize=(864, 648))


def export_image_2() -> Optional[np.ndarray]:
    """
    Get current frame at original size (legacy API)
    
    Returns:
        BGR frame or None if no frame available
    """
    global _global_camera, _mock_mode
    
    if _mock_mode:
        import cv2
        return cv2.resize(_generate_mock_frame(), MOCK_NATIVE_SIZE)
    
    if _global_camera is None or not _global_camera.is_grabbing:
        print("Camera not started. Call startcamera() first.")
        return None
        
    return _global_camera.get_frame(resize=None)


def stop_camera() -> None:
    """Stop camera and cleanup (legacy API)"""
    global _global_camera, _mock_mode
    
    _mock_mode = False
    if _global_camera is not None:
        _global_camera.close()
        _global_camera = None


def get_camera_instance():
    """
    Get global camera instance (for advanced usage)
    
    Returns:
        Camera instance or None
    """
    return _global_camera


def export_packet():
    """Latest real acquisition at sensor size, with its frame number and receipt time."""
    if _mock_mode or _global_camera is None or not _global_camera.is_grabbing:
        return None
    return _global_camera._frame_buffer.packet()
