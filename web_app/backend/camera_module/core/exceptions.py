"""Custom exceptions for camera operations"""


class CameraException(Exception):
    """Base exception for camera operations"""
    pass


class CameraNotOpenError(CameraException):
    """Raised when trying to use camera before opening it"""
    pass


class CameraGrabError(CameraException):
    """Raised when frame grabbing fails"""
    pass


class CameraConfigError(CameraException):
    """Raised when camera configuration is invalid"""
    pass
