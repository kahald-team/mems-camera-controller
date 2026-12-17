"""Image processing utilities

This module provides image processing functions for camera frames.
"""

import cv2
import numpy as np
from typing import Tuple, Optional, List


def resize_frame(frame: np.ndarray, width: int, height: int, interpolation: int = cv2.INTER_LINEAR) -> np.ndarray:
    """
    Resize frame to specified dimensions
    
    Args:
        frame: Input image
        width: Target width
        height: Target height
        interpolation: Interpolation method (default: INTER_LINEAR)
        
    Returns:
        Resized frame
    """
    if frame is None:
        raise ValueError("Input frame is None")
    return cv2.resize(frame, (width, height), interpolation=interpolation)


def crop_frame(frame: np.ndarray, x: int, y: int, width: int, height: int) -> np.ndarray:
    """
    Crop frame to specified region
    
    Args:
        frame: Input image
        x: Top-left x coordinate
        y: Top-left y coordinate
        width: Crop width
        height: Crop height
        
    Returns:
        Cropped frame
    """
    if frame is None:
        raise ValueError("Input frame is None")
    
    h, w = frame.shape[:2]
    
    # Clamp coordinates to image bounds
    x = max(0, min(x, w - 1))
    y = max(0, min(y, h - 1))
    x2 = min(x + width, w)
    y2 = min(y + height, h)
    
    return frame[y:y2, x:x2]


def calculate_sharpness(frame: np.ndarray, method: str = 'laplacian') -> float:
    """
    Calculate image sharpness
    
    Args:
        frame: Input image (BGR or grayscale)
        method: Sharpness calculation method
            - 'laplacian': Laplacian variance (default)
            - 'sobel': Sobel gradient magnitude
            - 'tenengrad': Tenengrad focus measure
        
    Returns:
        Sharpness score (higher = sharper)
    """
    if frame is None:
        raise ValueError("Input frame is None")
    
    # Convert to grayscale if needed
    if len(frame.shape) == 3:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    else:
        gray = frame
    
    if method == 'laplacian':
        # Laplacian variance (most common method)
        laplacian = cv2.Laplacian(gray, cv2.CV_64F)
        return laplacian.var()
    
    elif method == 'sobel':
        # Sobel gradient magnitude
        sobelx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        sobely = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        gradient_mag = np.sqrt(sobelx**2 + sobely**2)
        return gradient_mag.mean()
    
    elif method == 'tenengrad':
        # Tenengrad focus measure
        gx = cv2.Sobel(gray, cv2.CV_64F, 1, 0, ksize=3)
        gy = cv2.Sobel(gray, cv2.CV_64F, 0, 1, ksize=3)
        gradient = gx**2 + gy**2
        # Only consider gradients above threshold
        threshold = gradient.mean()
        return gradient[gradient > threshold].sum()
    
    else:
        raise ValueError(f"Unknown sharpness method: {method}")


def enhance_contrast(frame: np.ndarray, alpha: float = 1.5, beta: int = 0) -> np.ndarray:
    """
    Enhance frame contrast using linear transformation
    
    Args:
        frame: Input image
        alpha: Contrast control (1.0-3.0, default 1.5)
        beta: Brightness control (-100 to 100, default 0)
        
    Returns:
        Enhanced frame
    """
    if frame is None:
        raise ValueError("Input frame is None")
    
    return cv2.convertScaleAbs(frame, alpha=alpha, beta=beta)


def auto_contrast(frame: np.ndarray, clip_percent: float = 1.0) -> np.ndarray:
    """
    Automatic contrast adjustment using histogram stretching
    
    Args:
        frame: Input image (BGR or grayscale)
        clip_percent: Percentage of histogram to clip (0-5, default 1.0)
        
    Returns:
        Contrast-adjusted frame
    """
    if frame is None:
        raise ValueError("Input frame is None")
    
    if len(frame.shape) == 3:
        # Color image - apply to each channel
        result = np.zeros_like(frame)
        for i in range(3):
            result[:, :, i] = _stretch_channel(frame[:, :, i], clip_percent)
        return result
    else:
        # Grayscale image
        return _stretch_channel(frame, clip_percent)


def _stretch_channel(channel: np.ndarray, clip_percent: float) -> np.ndarray:
    """Histogram stretching for single channel"""
    hist, _ = np.histogram(channel.flatten(), 256, [0, 256])
    
    # Calculate cumulative distribution
    cumulative = hist.cumsum()
    total_pixels = cumulative[-1]
    
    # Find clip points
    clip_count = int(total_pixels * clip_percent / 100.0)
    
    # Find minimum and maximum values after clipping
    min_val = 0
    max_val = 255
    
    for i in range(256):
        if cumulative[i] >= clip_count:
            min_val = i
            break
    
    for i in range(255, -1, -1):
        if cumulative[i] <= (total_pixels - clip_count):
            max_val = i
            break
    
    # Stretch histogram
    if max_val > min_val:
        result = np.clip((channel.astype(float) - min_val) * 255.0 / (max_val - min_val), 0, 255)
        return result.astype(np.uint8)
    else:
        return channel


def draw_crosshair(frame: np.ndarray, center: Tuple[int, int], 
                   size: int = 20, color: Tuple[int, int, int] = (0, 255, 0),
                   thickness: int = 2) -> np.ndarray:
    """
    Draw crosshair at specified position
    
    Args:
        frame: Input image
        center: (x, y) center position
        size: Crosshair arm length
        color: BGR color tuple (default: green)
        thickness: Line thickness
        
    Returns:
        Frame with crosshair drawn
    """
    if frame is None:
        raise ValueError("Input frame is None")
    
    result = frame.copy()
    x, y = center
    
    # Horizontal line
    cv2.line(result, (x - size, y), (x + size, y), color, thickness)
    # Vertical line
    cv2.line(result, (x, y - size), (x, y + size), color, thickness)
    
    return result


def draw_circle(frame: np.ndarray, center: Tuple[int, int], radius: int,
                color: Tuple[int, int, int] = (0, 255, 0), thickness: int = 2) -> np.ndarray:
    """
    Draw circle at specified position
    
    Args:
        frame: Input image
        center: (x, y) center position
        radius: Circle radius
        color: BGR color tuple (default: green)
        thickness: Line thickness (-1 for filled)
        
    Returns:
        Frame with circle drawn
    """
    if frame is None:
        raise ValueError("Input frame is None")
    
    result = frame.copy()
    cv2.circle(result, center, radius, color, thickness)
    
    return result


def calculate_brightness(frame: np.ndarray) -> float:
    """
    Calculate average brightness of frame
    
    Args:
        frame: Input image (BGR or grayscale)
        
    Returns:
        Average brightness (0-255)
    """
    if frame is None:
        raise ValueError("Input frame is None")
    
    if len(frame.shape) == 3:
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    else:
        gray = frame
    
    return gray.mean()


def is_frame_blurry(frame: np.ndarray, threshold: float = 100.0) -> bool:
    """
    Check if frame is blurry based on sharpness threshold
    
    Args:
        frame: Input image
        threshold: Sharpness threshold (default: 100.0)
            - Lower values = more sensitive to blur
            - Typical range: 50-200
        
    Returns:
        True if blurry, False if sharp
    """
    sharpness = calculate_sharpness(frame)
    return sharpness < threshold


def stack_frames(frames: List[np.ndarray], layout: str = 'horizontal') -> np.ndarray:
    """
    Stack multiple frames into single image
    
    Args:
        frames: List of frames to stack
        layout: 'horizontal' or 'vertical'
        
    Returns:
        Stacked frame
    """
    if not frames:
        raise ValueError("Frame list is empty")
    
    if layout == 'horizontal':
        return np.hstack(frames)
    elif layout == 'vertical':
        return np.vstack(frames)
    else:
        raise ValueError(f"Unknown layout: {layout}")
