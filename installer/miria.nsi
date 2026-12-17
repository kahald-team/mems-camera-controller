Unicode True
!include "MUI2.nsh"
!include "x64.nsh"
!include "LogicLib.nsh"
!include "WinVer.nsh"

!ifndef PAYLOAD
  !error "Pass /DPAYLOAD=<assembled app directory>"
!endif
!ifndef APP_VERSION
  !error "Pass /DAPP_VERSION=<app version>"
!endif
!ifndef OUTPUT
  !error "Pass /DOUTPUT=<setup exe path>"
!endif
!ifndef ARCHIVE
  !error "Pass /DARCHIVE=<payload.7z>"
!endif
!ifndef EXTRACTOR
  !error "Pass /DEXTRACTOR=<7-Zip directory>"
!endif
Name "MEMS Camera Controller"
OutFile "${OUTPUT}"
InstallDir "$PROGRAMFILES64\MEMS Camera Controller"
InstallDirRegKey HKLM "Software\Kahald\MEMSCameraController" "InstallDir"
RequestExecutionLevel admin
SetCompressor zlib
SetDatablockOptimize on
Icon "..\src-tauri\icons\icon.ico"
UninstallIcon "..\src-tauri\icons\icon.ico"
ShowInstDetails show
!define MUI_ABORTWARNING
!define MUI_WELCOMEPAGE_TEXT "Online setup installs MEMS Camera Controller and camera support, then downloads missing Python libraries and Microsoft runtimes. Internet access is required."
!insertmacro MUI_PAGE_WELCOME
!define MUI_LICENSEPAGE_TEXT_TOP "The camera runtime has its own Hikrobot license terms. Review these before continuing. Third-party notices are also included in the installed camera\licenses folder."
!insertmacro MUI_PAGE_LICENSE "${PAYLOAD}\camera\licenses\Hikrobot-License.rtf"
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"

Function .onInit
  ${IfNot} ${AtLeastWin10}
    MessageBox MB_ICONSTOP "MEMS Camera Controller requires Windows 10 or Windows 11 x64."
    Abort
  ${EndIf}
  ${IfNot} ${RunningX64}
    MessageBox MB_ICONSTOP "This installer requires Windows x64."
    Abort
  ${EndIf}
  ${If} ${IsNativeARM64}
    MessageBox MB_ICONSTOP "This package requires an Intel/AMD x64 Windows computer."
    Abort
  ${EndIf}
  SetRegView 64
  FindWindow $0 "" "MEMS Camera Controller"
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Close MEMS Camera Controller before installing or updating it."
    Abort
  ${EndIf}
FunctionEnd

Section "MEMS Camera Controller" SEC_MAIN
  AddSize 500000
  SetShellVarContext all
  SetOutPath "$INSTDIR"
  InitPluginsDir
  SetOutPath "$PLUGINSDIR"
  File "${EXTRACTOR}\7z.exe"
  File "${EXTRACTOR}\7z.dll"
  SetCompress off
  File /oname=payload.7z "${ARCHIVE}"
  SetCompress auto
  DetailPrint "Extracting the application and camera support..."
  nsExec::ExecToLog '"$PLUGINSDIR\7z.exe" x "$PLUGINSDIR\payload.7z" "-o$INSTDIR" -y'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Payload extraction failed (code $0). Check free disk space and retry."
    SetErrorLevel 1
    Abort
  ${EndIf}
  SetOutPath "$INSTDIR"
  ; A failed prerequisite still leaves an uninstall entry for the app files.
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController" "DisplayName" "MEMS Camera Controller"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  DetailPrint "Installing signed USB3 camera driver..."
  nsExec::ExecToLog '"$WINDIR\Sysnative\pnputil.exe" /add-driver "$INSTDIR\camera\driver\mvu3v.inf" /install'
  Pop $0
  ; 259 (ERROR_NO_MORE_ITEMS): the package is in the driver store but no device
  ; was updated, e.g. the same driver came with MVS or no camera is plugged in.
  ${If} $0 == 3010
    SetRebootFlag true
  ${ElseIf} $0 == 259
    DetailPrint "Camera driver is already installed or no camera is connected; continuing."
  ${ElseIf} $0 != 0
    MessageBox MB_ICONSTOP "Camera driver setup failed (code $0). Installation is incomplete. See Windows setupapi.dev.log. No certificate or driver-signature policy was changed."
    SetErrorLevel 1
    Abort
  ${EndIf}

  DetailPrint "Downloading/installing private Python and missing runtimes..."
  nsExec::ExecToLog /TIMEOUT=1800000 '"$WINDIR\Sysnative\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -ExecutionPolicy Bypass -File "$INSTDIR\installer-online\install-runtime.ps1" -InstallRoot "$INSTDIR"'
  Pop $0
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Online runtime setup failed (code $0). Check the internet connection and $INSTDIR\online-install.log, then rerun setup."
    SetErrorLevel 1
    Abort
  ${EndIf}
  IfFileExists "$INSTDIR\reboot-required" 0 +2
    SetRebootFlag true
  WriteRegStr HKLM "Software\Kahald\MEMSCameraController" "InstallDir" "$INSTDIR"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController" "DisplayName" "MEMS Camera Controller"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController" "Publisher" "Kahald Team"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController" "DisplayVersion" "${APP_VERSION}"
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController" "UninstallString" '$\"$INSTDIR\Uninstall.exe$\"'
  WriteRegStr HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController" "DisplayIcon" "$INSTDIR\app.ico"
  CreateDirectory "$SMPROGRAMS\MEMS Camera Controller"
  Delete "$SMPROGRAMS\MEMS Camera Controller\MEMS Camera Controller.lnk"
  Delete "$DESKTOP\MEMS Camera Controller.lnk"
  CreateShortcut "$SMPROGRAMS\MEMS Camera Controller\MEMS Camera Controller.lnk" "$INSTDIR\mems-camera-controller.exe" "" "$INSTDIR\app.ico"
  CreateShortcut "$DESKTOP\MEMS Camera Controller.lnk" "$INSTDIR\mems-camera-controller.exe" "" "$INSTDIR\app.ico"
SectionEnd

Section "Uninstall"
  SetShellVarContext all
  SetRegView 64
  Delete "$DESKTOP\MEMS Camera Controller.lnk"
  Delete "$SMPROGRAMS\MEMS Camera Controller\MEMS Camera Controller.lnk"
  RMDir "$SMPROGRAMS\MEMS Camera Controller"
  ; Only remove paths belonging to this package, never a chosen directory tree.
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\installer-online"
  RMDir /r "$INSTDIR\camera"
  RMDir /r "$INSTDIR\desktop"
  RMDir /r "$INSTDIR\web_app"
  Delete "$INSTDIR\mems-camera-controller.exe"
  Delete "$INSTDIR\WebView2Loader.dll"
  Delete "$INSTDIR\MicrosoftEdgeWebView2RuntimeInstallerX64.exe"
  Delete "$INSTDIR\VC_redist.x64.exe"
  Delete "$INSTDIR\runtime.local.json"
  Delete "$INSTDIR\python-packages.lock.json"
  Delete "$INSTDIR\payload-sha256.json"
  Delete "$INSTDIR\miria-package-id.txt"
  Delete "$INSTDIR\installation-check.json"
  Delete "$INSTDIR\runtime-ready"
  Delete "$INSTDIR\reboot-required"
  Delete "$INSTDIR\online-install.log"
  Delete "$INSTDIR\LICENSE-LUCIDE.txt"
  Delete "$INSTDIR\LICENSE-7ZIP.txt"
  Delete "$INSTDIR\app.ico"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
  DeleteRegKey HKLM "Software\Kahald\MEMSCameraController"
  DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\MEMSCameraController"
  ; Shared camera drivers, WebView2 and user experiment data remain installed.
SectionEnd

Function un.onInit
  FileOpen $1 "$INSTDIR\miria-package-id.txt" r
  IfErrors invalid_install
  FileRead $1 $2
  FileClose $1
  ${If} $2 != "vn.mems.camera-controller"
    Goto invalid_install
  ${EndIf}
  FindWindow $0 "" "MEMS Camera Controller"
  ${If} $0 != 0
    MessageBox MB_ICONSTOP "Close MEMS Camera Controller before uninstalling it."
    Abort
  ${EndIf}
  Return
  invalid_install:
    MessageBox MB_ICONSTOP "The application package marker is missing or invalid. No files were removed."
    Abort
FunctionEnd

Function .onVerifyInstDir
  IfFileExists "$INSTDIR\python\*" 0 verified_directory
  IfFileExists "$INSTDIR\miria-package-id.txt" verified_directory 0
  Abort
  verified_directory:
FunctionEnd
