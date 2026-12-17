"""Pixel format conversion utilities

This module provides pixel format conversion functions that match
the original camera_utilities behavior exactly.
"""

import numpy as np
import cv2
import sys
from pathlib import Path
from typing import Optional
from ctypes import c_ubyte, byref, sizeof, memset, cdll

# Import from drivers using relative import
from ..drivers.MvCameraControl_class import MV_CC_PIXEL_CONVERT_PARAM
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
    PixelType_Gvsp_RGB8_Packed
)


def is_mono_data(pixel_type: int) -> bool:
    """
    Check if pixel type is monochrome (matches old CameraOperation.Is_mono_data)
    
    Args:
        pixel_type: Pixel type enum value
        
    Returns:
        True if monochrome, False otherwise
    """
    return pixel_type in [
        PixelType_Gvsp_Mono8,
        PixelType_Gvsp_Mono10,
        PixelType_Gvsp_Mono10_Packed,
        PixelType_Gvsp_Mono12,
        PixelType_Gvsp_Mono12_Packed
    ]


def is_color_data(pixel_type: int) -> bool:
    """
    Check if pixel type is color (matches old CameraOperation.Is_color_data)
    
    Args:
        pixel_type: Pixel type enum value
        
    Returns:
        True if color, False otherwise
    """
    return pixel_type in [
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


def mono_to_numpy(data, width: int, height: int) -> np.ndarray:
    """
    Convert monochrome buffer to numpy array (matches old CameraOperation.Mono_numpy)
    
    Args:
        data: Raw monochrome image buffer
        width: Image width
        height: Image height
        
    Returns:
        Grayscale numpy array (H, W, 1)
    """
    data_ = np.frombuffer(data, count=int(width * height), dtype=np.uint8, offset=0)
    data_mono_arr = data_.reshape(height, width)
    numArray = np.zeros([height, width, 1], "uint8")
    numArray[:, :, 0] = data_mono_arr
    return numArray


def color_to_numpy(data, width: int, height: int) -> np.ndarray:
    """
    Convert RGB buffer to BGR numpy array (matches old CameraOperation.Color_numpy)
    
    Args:
        data: RGB image buffer
        width: Image width
        height: Image height
        
    Returns:
        BGR numpy array (H, W, 3)
    """
    data_ = np.frombuffer(data, count=int(width * height * 3), dtype=np.uint8, offset=0)
    data_r = data_[0:width * height * 3:3]
    data_g = data_[1:width * height * 3:3]
    data_b = data_[2:width * height * 3:3]

    data_r_arr = data_r.reshape(height, width)
    data_g_arr = data_g.reshape(height, width)
    data_b_arr = data_b.reshape(height, width)
    
    numArray = np.zeros([height, width, 3], "uint8")
    numArray[:, :, 2] = data_r_arr  # R channel -> BGR[2]
    numArray[:, :, 1] = data_g_arr  # G channel -> BGR[1]
    numArray[:, :, 0] = data_b_arr  # B channel -> BGR[0]
    
    return numArray


def convert_mono_to_bgr(data, width: int, height: int) -> np.ndarray:
    """
    Convert monochrome image to BGR by duplicating channels
    
    Args:
        data: Raw monochrome buffer
        width: Image width
        height: Image height
        
    Returns:
        BGR numpy array (H, W, 3)
    """
    data_ = np.frombuffer(data, count=int(width * height), dtype=np.uint8, offset=0)
    data_mono_arr = data_.reshape(height, width)
    # Duplicate mono channel to create BGR
    numArray = np.stack([data_mono_arr, data_mono_arr, data_mono_arr], axis=2)
    return numArray


def get_pixel_type_name(pixel_type: int) -> str:
    """
    Get human-readable pixel type name for debugging
    
    Args:
        pixel_type: Pixel type enum value
        
    Returns:
        String name of pixel type
    """
    pixel_types = {
        PixelType_Gvsp_Mono8: "Mono8",
        PixelType_Gvsp_Mono10: "Mono10",
        PixelType_Gvsp_Mono12: "Mono12",
        PixelType_Gvsp_BayerGR8: "BayerGR8",
        PixelType_Gvsp_BayerRG8: "BayerRG8",
        PixelType_Gvsp_BayerGB8: "BayerGB8",
        PixelType_Gvsp_BayerBG8: "BayerBG8",
        PixelType_Gvsp_RGB8_Packed: "RGB8_Packed",
        PixelType_Gvsp_YUV422_Packed: "YUV422_Packed",
    }
    return pixel_types.get(pixel_type, f"Unknown({pixel_type})")
