"""Main Camera class - Thread-safe implementation"""

import sys
import threading
import numpy as np
from typing import Optional, Tuple
from pathlib import Path
from ctypes import cast, POINTER, c_ubyte, byref, sizeof, memset
import cv2

# Import drivers using relative import
from ..drivers.MvCameraControl_class import (
    MvCamera, MV_CC_DEVICE_INFO_LIST, MV_CC_DEVICE_INFO,
    MV_FRAME_OUT_INFO_EX, MVCC_INTVALUE, MV_SAVE_IMAGE_PARAM_EX,
    MV_CC_PIXEL_CONVERT_PARAM, MV_Image_Jpeg
)
from ..drivers.CameraParams_const import (
    MV_USB_DEVICE, MV_ACCESS_Exclusive, MV_GIGE_DEVICE
)
from ..drivers.CameraParams_header import (
    MV_TRIGGER_MODE_OFF
)
from ..drivers.PixelType_header import (
    PixelType_Gvsp_Mono8, PixelType_Gvsp_Mono10, PixelType_Gvsp_Mono10_Packed,
    PixelType_Gvsp_Mono12, PixelType_Gvsp_Mono12_Packed,
    PixelType_Gvsp_BayerGR8, PixelType_Gvsp_BayerRG8, PixelType_Gvsp_BayerGB8, PixelType_Gvsp_BayerBG8,
    PixelType_Gvsp_BayerGR10, PixelType_Gvsp_BayerRG10, PixelType_Gvsp_BayerGB10, PixelType_Gvsp_BayerBG10,
    PixelType_Gvsp_BayerGR12, PixelType_Gvsp_BayerRG12, PixelType_Gvsp_BayerGB12, PixelType_Gvsp_BayerBG12,
    PixelType_Gvsp_BayerGR10_Packed, PixelType_Gvsp_BayerRG10_Packed,
    PixelType_Gvsp_BayerGB10_Packed, PixelType_Gvsp_BayerBG10_Packed,
    PixelType_Gvsp_BayerGR12_Packed, PixelType_Gvsp_BayerRG12_Packed,
    PixelType_Gvsp_BayerGB12_Packed, PixelType_Gvsp_BayerBG12_Packed,
    PixelType_Gvsp_YUV422_Packed, PixelType_Gvsp_YUV422_YUYV_Packed,
    PixelType_Gvsp_BGR8_Packed
)

from .frame_buffer import FrameBuffer
from .exceptions import CameraException, CameraNotOpenError, CameraGrabError
from ..config.camera_config import CameraConfig


class Camera:
    """
    Thread-safe camera interface for HIK Vision cameras
    
    Features:
    - Thread-safe frame capture and retrieval
    - Configurable resolution, packet size, trigger mode
    - Automatic pixel format conversion to BGR
    - Context manager support (with statement)
    
    Example:
        with Camera() as cam:
            cam.open()
            cam.start_grabbing()
            frame = cam.get_frame()
            cam.save_frame("output.jpg")
    """
    
    def __init__(self, config: Optional[CameraConfig] = None):
        """
        Initialize camera with configuration
        
        Args:
            config: Camera configuration (uses default if None)
        """
        self.config = config or CameraConfig()
        self._camera = MvCamera()
        self._device_list = MV_CC_DEVICE_INFO_LIST()
        self.n_payload_size = 0  # Will be set during open()
        self._is_open = False
        self._is_grabbing = False
        self._frame_buffer = FrameBuffer()
        self._grab_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        
    def enumerate_devices(self) -> int:
        """
        Enumerate available USB cameras
        
        Returns:
            Number of devices found
            
        Raises:
            CameraException: If enumeration fails
        """
        tlayerType = MV_USB_DEVICE
        ret = self._camera.MV_CC_EnumDevices(tlayerType, self._device_list)
        
        if ret != 0:
            raise CameraException(f"Enum devices failed! ret = {hex(ret)}")
            
        if self._device_list.nDeviceNum == 0:
            raise CameraException("No camera devices found!")
            
        return self._device_list.nDeviceNum
        
    def open(self, device_index: int = 0) -> None:
        """
        Open camera device and configure parameters
        
        Args:
            device_index: Camera index (0 for first camera)
            
        Raises:
            CameraException: If open or configuration fails
        """
        if self._is_open:
            return
            
        # Enumerate devices
        num_devices = self.enumerate_devices()
        
        if device_index >= num_devices:
            raise CameraException(f"Device index {device_index} out of range (found {num_devices} devices)")
            
        # Create handle
        stDeviceList = cast(self._device_list.pDeviceInfo[device_index], 
                           POINTER(MV_CC_DEVICE_INFO)).contents
        ret = self._camera.MV_CC_CreateHandle(stDeviceList)
        
        if ret != 0:
            raise CameraException(f"Create handle failed! ret = {hex(ret)}")
            
        # Open device
        ret = self._camera.MV_CC_OpenDevice(self.config.access_mode)
        if ret != 0:
            raise CameraException(f"Open device failed! ret = {hex(ret)}")
            
        # Configure camera
        self._configure_camera()
        self._is_open = True
        
    def _configure_camera(self) -> None:
        """Configure camera parameters (same logic as old CameraOperation.Open_device)"""
        # Detect network optimal packet size (GigE cameras only)
        stDeviceList = cast(self._device_list.pDeviceInfo[0], POINTER(MV_CC_DEVICE_INFO)).contents
        if stDeviceList.nTLayerType == MV_GIGE_DEVICE:
            nPacketSize = self._camera.MV_CC_GetOptimalPacketSize()
            if int(nPacketSize) > 0:
                ret = self._camera.MV_CC_SetIntValue("GevSCPSPacketSize", nPacketSize)
                if ret != 0:
                    print(f"Warning: set packet size failed! ret = {hex(ret)}")
            else:
                print(f"Warning: get optimal packet size failed! ret = {hex(nPacketSize)}")
        
        # Get payload size
        stParam = MVCC_INTVALUE()
        memset(byref(stParam), 0, sizeof(MVCC_INTVALUE))
        ret = self._camera.MV_CC_GetIntValue("PayloadSize", stParam)
        if ret != 0:
            raise CameraException(f"Get payload size failed! ret = {hex(ret)}")
        self.n_payload_size = stParam.nCurValue
        
        # Set trigger mode (OFF = continuous, ON = software trigger)
        trigger_mode = MV_TRIGGER_MODE_OFF if self.config.trigger_mode == 0 else 1
        ret = self._camera.MV_CC_SetEnumValue("TriggerMode", trigger_mode)
        if ret != 0:
            raise CameraException(f"Set trigger mode failed! ret = {hex(ret)}")
                    
    def start_grabbing(self) -> None:
        """
        Start continuous frame grabbing in background thread
        
        Raises:
            CameraNotOpenError: If camera not opened
            CameraException: If start grabbing fails
        """
        if not self._is_open:
            raise CameraNotOpenError("Camera must be opened before grabbing")
            
        if self._is_grabbing:
            return
            
        ret = self._camera.MV_CC_StartGrabbing()
        if ret != 0:
            raise CameraException(f"Start grabbing failed! ret = {hex(ret)}")
            
        self._is_grabbing = True
        self._stop_event.clear()
        
        # Start grab thread
        self._grab_thread = threading.Thread(target=self._grab_loop, daemon=True)
        self._grab_thread.start()
        
    def _grab_loop(self) -> None:
        """Background thread for continuous frame grabbing"""
        while not self._stop_event.is_set():
            try:
                frame = self._capture_single_frame()
                if frame is not None:
                    self._frame_buffer.update(frame)
            except Exception as e:
                # Log error but continue grabbing
                print(f"Frame capture error: {e}")
                
    def _capture_single_frame(self) -> Optional[np.ndarray]:
        """
        Capture single frame from camera (matches old CameraOperation.Work_thread logic)
        
        Returns:
            BGR numpy array or None if capture fails
        """
        stFrameInfo = MV_FRAME_OUT_INFO_EX()
        buf_cache = (c_ubyte * self.n_payload_size)()
        
        ret = self._camera.MV_CC_GetOneFrameTimeout(byref(buf_cache), self.n_payload_size, stFrameInfo, 1000)
        
        if ret != 0:
            return None
        
        # Convert pixel format to BGR
        try:
            numArray = self._convert_frame_to_bgr(buf_cache, stFrameInfo)
            return numArray
        except Exception as e:
            print(f"Frame conversion error: {e}")
            return None
    
    def _is_mono_data(self, enGvspPixelType: int) -> bool:
        """Check if pixel type is monochrome (same logic as old code)"""
        return enGvspPixelType in [
            PixelType_Gvsp_Mono8, PixelType_Gvsp_Mono10,
            PixelType_Gvsp_Mono10_Packed, PixelType_Gvsp_Mono12,
            PixelType_Gvsp_Mono12_Packed
        ]
    
    def _is_color_data(self, enGvspPixelType: int) -> bool:
        """Check if pixel type is color (same logic as old code)"""
        return enGvspPixelType in [
            PixelType_Gvsp_BayerGR8, PixelType_Gvsp_BayerRG8,
            PixelType_Gvsp_BayerGB8, PixelType_Gvsp_BayerBG8,
            PixelType_Gvsp_BayerGR10, PixelType_Gvsp_BayerRG10,
            PixelType_Gvsp_BayerGB10, PixelType_Gvsp_BayerBG10,
            PixelType_Gvsp_BayerGR12, PixelType_Gvsp_BayerRG12,
            PixelType_Gvsp_BayerGB12, PixelType_Gvsp_BayerBG12,
            PixelType_Gvsp_BayerGR10_Packed, PixelType_Gvsp_BayerRG10_Packed,
            PixelType_Gvsp_BayerGB10_Packed, PixelType_Gvsp_BayerBG10_Packed,
            PixelType_Gvsp_BayerGR12_Packed, PixelType_Gvsp_BayerRG12_Packed,
            PixelType_Gvsp_BayerGB12_Packed, PixelType_Gvsp_BayerBG12_Packed,
            PixelType_Gvsp_YUV422_Packed, PixelType_Gvsp_YUV422_YUYV_Packed
        ]
    
    def _convert_frame_to_bgr(self, buf_cache, stFrameInfo) -> np.ndarray:
        """
        Convert camera frame to BGR format (same logic as old CameraOperation.Work_thread)
        
        Args:
            buf_cache: Raw frame buffer from camera
            stFrameInfo: Frame information structure
            
        Returns:
            BGR numpy array
        """
        width = stFrameInfo.nWidth
        height = stFrameInfo.nHeight
        pixel_type = stFrameInfo.enPixelType
        
        if self._is_color_data(pixel_type):
            # The SDK writes BGR straight into the result: every extra copy of a
            # full-size frame costs milliseconds and makes the grab loop miss frames.
            numArray = np.empty((height, width, 3), dtype=np.uint8)
            stConvertParam = MV_CC_PIXEL_CONVERT_PARAM()
            memset(byref(stConvertParam), 0, sizeof(stConvertParam))
            stConvertParam.nWidth = width
            stConvertParam.nHeight = height
            stConvertParam.pSrcData = buf_cache
            stConvertParam.nSrcDataLen = stFrameInfo.nFrameLen
            stConvertParam.enSrcPixelType = pixel_type
            stConvertParam.enDstPixelType = PixelType_Gvsp_BGR8_Packed
            stConvertParam.pDstBuffer = numArray.ctypes.data_as(POINTER(c_ubyte))
            stConvertParam.nDstBufferSize = numArray.nbytes

            ret = self._camera.MV_CC_ConvertPixelType(stConvertParam)
            if ret != 0:
                raise CameraException(f"Convert pixel type failed! ret = {hex(ret)}")

        elif self._is_mono_data(pixel_type):
            # Monochrome image - convert to BGR by duplicating channels
            data_ = np.frombuffer(buf_cache, count=int(width * height), dtype=np.uint8, offset=0)
            data_mono_arr = data_.reshape(height, width)
            numArray = np.stack([data_mono_arr, data_mono_arr, data_mono_arr], axis=2)
            
        else:
            raise CameraException(f"Unsupported pixel type: {pixel_type}")
        
        return numArray
    
    def stop_grabbing(self) -> None:
        """Stop frame grabbing"""
        if not self._is_grabbing:
            return
            
        self._stop_event.set()
        
        if self._grab_thread is not None:
            self._grab_thread.join(timeout=2.0)
            
        ret = self._camera.MV_CC_StopGrabbing()
        if ret != 0:
            raise CameraException(f"Stop grabbing failed! ret = {hex(ret)}")
            
        self._is_grabbing = False
        
    def get_frame(self, resize: Optional[Tuple[int, int]] = None) -> Optional[np.ndarray]:
        """
        Get latest frame from buffer (thread-safe)
        
        Args:
            resize: Target size (width, height) or None for original size
            
        Returns:
            BGR frame or None if no frame available
        """
        frame = self._frame_buffer.get()
        
        if frame is not None and resize is not None:
            frame = cv2.resize(frame, resize)
            
        return frame
        
    def save_frame(self, filepath: str, resize: Optional[Tuple[int, int]] = None) -> bool:
        """
        Save current frame to file
        
        Args:
            filepath: Output file path (JPG format)
            resize: Target size (width, height) or None for original size
            
        Returns:
            True if successful, False otherwise
        """
        frame = self.get_frame(resize=resize)
        
        if frame is None:
            return False
            
        return cv2.imwrite(filepath, frame)
    
    def get_direct_frame(self) -> Optional[np.ndarray]:
        """
        Get frame directly from camera without buffering (like old get_stream_frame)
        Useful for one-shot capture without continuous grabbing
        
        Returns:
            BGR frame or None if capture fails
        """
        if not self._is_open:
            return None
            
        stFrameInfo = MV_FRAME_OUT_INFO_EX()
        buf_cache = (c_ubyte * self.n_payload_size)()
        
        ret = self._camera.MV_CC_GetImageForBGR(buf_cache, self.n_payload_size, stFrameInfo, 1000)
        
        if ret == 0:
            frame = np.frombuffer(buf_cache, dtype=np.uint8).reshape(
                (stFrameInfo.nHeight, stFrameInfo.nWidth, 3)
            )
            return frame
        return None
        
    def close(self) -> None:
        """Close camera and cleanup resources"""
        if self._is_grabbing:
            self.stop_grabbing()
            
        if self._is_open:
            self._camera.MV_CC_CloseDevice()
            self._camera.MV_CC_DestroyHandle()
            self._is_open = False
            
        self._frame_buffer.clear()
        
    def __enter__(self):
        """Context manager entry"""
        return self
        
    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.close()
        
    @property
    def is_open(self) -> bool:
        """Check if camera is open"""
        return self._is_open
        
    @property
    def is_grabbing(self) -> bool:
        """Check if camera is grabbing frames"""
        return self._is_grabbing
        
    @property
    def frame_count(self) -> int:
        """Get total frames captured"""
        return self._frame_buffer.get_frame_count()
