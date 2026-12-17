"""Thread-safe frame buffer for camera operations"""

import threading
import time
import numpy as np
from typing import Optional


class FrameBuffer:
    """Thread-safe buffer for storing camera frames"""
    
    def __init__(self):
        self._frame: Optional[np.ndarray] = None
        self._lock = threading.Lock()
        self._frame_count = 0
        self._received_at = 0.0
        
    def update(self, frame: np.ndarray) -> None:
        """
        Update the buffer with a new frame (thread-safe)
        
        Args:
            frame: New frame to store
        """
        with self._lock:
            self._frame = frame.copy() if frame is not None else None
            self._frame_count += 1
            self._received_at = time.perf_counter()  # monotonic ticks every ~16 ms on Windows

    def packet(self):
        """Atomic acquisition identity and host receipt time (not exposure time)."""
        with self._lock:
            if self._frame is None:
                return None
            return {"frame": self._frame.copy(), "frame_id": self._frame_count,
                    "received_at": self._received_at, "clock": "host_receipt"}
            
    def get(self) -> Optional[np.ndarray]:
        """
        Get the current frame (thread-safe)
        
        Returns:
            Copy of current frame or None if no frame available
        """
        with self._lock:
            return self._frame.copy() if self._frame is not None else None
            
    def get_frame_count(self) -> int:
        """Get total number of frames captured"""
        with self._lock:
            return self._frame_count
            
    def clear(self) -> None:
        """Clear the buffer"""
        with self._lock:
            self._frame = None
