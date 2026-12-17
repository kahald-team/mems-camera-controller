"""Camera configuration dataclass"""

from dataclasses import dataclass, field
from typing import Optional


@dataclass
class CameraConfig:
    """
    Camera configuration parameters
    
    Attributes:
        access_mode: Camera access mode (1=Exclusive, 2=ExclusiveWithSwitch, etc.)
        trigger_mode: 0=Off (continuous), 1=On (software trigger)
        packet_size: Network packet size (None=auto-detect optimal)
        default_width: Default frame width for resize
        default_height: Default frame height for resize
        timeout_ms: Frame capture timeout in milliseconds
        exposure_time: Camera exposure time in microseconds (None=auto)
        gain: Camera gain value (None=auto)
        frame_rate: Target frame rate in FPS (None=auto)
    """
    
    # Access and trigger settings
    access_mode: int = 1  # MV_ACCESS_Exclusive
    trigger_mode: int = 0  # Continuous mode (0=Off, 1=On)
    
    # Image settings
    default_width: int = 864
    default_height: int = 648
    
    # Network settings
    packet_size: Optional[int] = None  # Auto-detect optimal packet size
    
    # Capture settings
    timeout_ms: int = 1000  # Frame capture timeout
    
    # Camera parameters (optional - None means use camera defaults)
    exposure_time: Optional[float] = None  # Microseconds
    gain: Optional[float] = None  # Gain value
    frame_rate: Optional[float] = None  # FPS
    
    def __post_init__(self):
        """Validate configuration parameters"""
        # Validate access mode
        if self.access_mode not in [1, 2, 3, 4]:
            raise ValueError(f"Invalid access_mode: {self.access_mode}. Must be 1-4.")
            
        # Validate trigger mode
        if self.trigger_mode not in [0, 1]:
            raise ValueError(f"Invalid trigger_mode: {self.trigger_mode}. Must be 0 (Off) or 1 (On).")
            
        # Validate resolution
        if self.default_width <= 0 or self.default_height <= 0:
            raise ValueError(f"Invalid resolution: {self.default_width}x{self.default_height}")
            
        # Validate timeout
        if self.timeout_ms <= 0:
            raise ValueError(f"Invalid timeout_ms: {self.timeout_ms}. Must be > 0.")
            
        # Validate optional parameters
        if self.exposure_time is not None and self.exposure_time < 0:
            raise ValueError(f"Invalid exposure_time: {self.exposure_time}. Must be >= 0.")
            
        if self.gain is not None and self.gain < 0:
            raise ValueError(f"Invalid gain: {self.gain}. Must be >= 0.")
            
        if self.frame_rate is not None and self.frame_rate <= 0:
            raise ValueError(f"Invalid frame_rate: {self.frame_rate}. Must be > 0.")
    
    @classmethod
    def from_defaults(cls) -> 'CameraConfig':
        """
        Create configuration with default settings (same as old camera_utilities)
        
        Returns:
            CameraConfig with settings matching original implementation
        """
        return cls(
            access_mode=1,
            trigger_mode=0,
            default_width=864,
            default_height=648,
            packet_size=None,
            timeout_ms=1000
        )
    
    @classmethod
    def for_high_speed(cls) -> 'CameraConfig':
        """
        Create configuration optimized for high-speed capture
        
        Returns:
            CameraConfig with high frame rate settings
        """
        return cls(
            access_mode=1,
            trigger_mode=0,
            default_width=864,
            default_height=648,
            packet_size=None,
            timeout_ms=500,  # Shorter timeout for high speed
            exposure_time=5000,  # 5ms exposure
            frame_rate=60.0  # 60 FPS
        )
    
    @classmethod
    def for_triggered(cls) -> 'CameraConfig':
        """
        Create configuration for software-triggered capture
        
        Returns:
            CameraConfig with software trigger enabled
        """
        return cls(
            access_mode=1,
            trigger_mode=1,  # Trigger ON
            default_width=864,
            default_height=648,
            packet_size=None,
            timeout_ms=2000  # Longer timeout for triggered mode
        )
