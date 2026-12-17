# Camera deployment on Windows

The camera service uses the Hikrobot SDK directly through `MvCameraControl.dll`.
It does not need the MVS client to be running. The current enumeration path is
USB3 (`MV_USB_DEVICE`); GigE support has not been validated by this deployment.

## Installed application

The online installer includes a private x64 SDK runtime and the original USB3
driver files. It uses Windows `pnputil /add-driver /install` with the signed
driver catalog. Device matching and driver ranking remain controlled by Windows;
the installer does not import certificates or disable signature enforcement.

The runner adds private DLL directories and sets `MVS_CAMERA_CONTROL_DLL` for its
own worker. Installer preflight verifies that the SDK actually loaded from the
application directory. Python/libraries and missing Microsoft runtimes are
downloaded during installation.

## Build machine

Provide the official installed MVS x64 runtime, USB3 driver and license. The
default SDK source is `C:/Program Files (x86)/Common Files/MVS`; override with
`MIRIA_MVS_SOURCE`. Set `MIRIA_MVS_LICENSE` to the English license RTF from the
official distribution. SDK binaries and drivers are not stored in this repository.

For development without an assembled payload, the camera module can use the
installed MVS runtime. A connected camera is not required to build the UI.

## Validation and redistribution

The tested SDK reports API version `0x4080202`. Its private DLL loads successfully,
and USB enumeration completed with no camera attached. This does not verify image
capture on a new computer. Test the full installer, device recognition, capture,
recording and shutdown on a clean target Windows installation before deployment.

Hikrobot's SDK/driver distribution has separate license restrictions. Keeping
notices does not itself grant redistribution rights. Confirm the applicable
rights before distributing an installer containing these files.

Official resources: [Hikrobot Download Center](https://www.hikrobotics.com/en/machinevision/service/download/?module=0).
