Unicode true
RequestExecutionLevel user
!include "MUI2.nsh"
!include "LogicLib.nsh"
Name "ROTWORKS | Iron Forge Beta"
OutFile "..\ROTWORKS-Setup-0.1.16.exe"
InstallDir "$LOCALAPPDATA\Programs\ROTWORKS Iron Forge Beta"
SetCompressor /SOLID lzma
Icon "ROTWORKS.ico"
UninstallIcon "ROTWORKS.ico"
VIProductVersion "0.1.16.0"
VIAddVersionKey "ProductName" "ROTWORKS Iron Forge"
VIAddVersionKey "FileDescription" "ROTWORKS HOI IV Development Kit Setup"
VIAddVersionKey "FileVersion" "0.1.16"
VIAddVersionKey "LegalCopyright" "ROTWORKS Software"
!define MUI_ICON "ROTWORKS.ico"
!define MUI_UNICON "ROTWORKS.ico"
!define MUI_WELCOMEPAGE_TITLE "Install ROTWORKS $\r$\nIron Forge Beta"
!define MUI_WELCOMEPAGE_TEXT "HOI IV Development Kit   /   0.1.16$\r$\n$\r$\nReview game logs, inspect mod projects and preview localization repairs.$\r$\n$\r$\nSetup installs for your Windows account and adds a Start menu shortcut. Close any running copy before continuing."
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\ROTWORKS.exe"
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "English"
!define KEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\ROTWORKS-IronForge-Beta"
Section
  SetShellVarContext current
  IfFileExists "$INSTDIR\*.*" 0 ready
  IfFileExists "$INSTDIR\ironforge-beta.marker" ready
  MessageBox MB_OK "This folder already contains unrelated files. Setup stopped." /SD IDOK
  SetErrorLevel 1
  Abort
ready:
  SetOutPath "$INSTDIR"
  ClearErrors
  File /r "..\.work\win16\dist\ROTWORKS\*.*"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  FileOpen $0 "$INSTDIR\ironforge-beta.marker" w
  FileWrite $0 "ROTWORKS 0.1.16"
  FileClose $0
  IfErrors failed
  ${If} $INSTDIR == "$LOCALAPPDATA\Programs\ROTWORKS Iron Forge Beta"
    CreateShortcut "$SMPROGRAMS\ROTWORKS Iron Forge Beta.lnk" "$INSTDIR\ROTWORKS.exe"
    WriteRegStr HKCU "${KEY}" "DisplayName" "ROTWORKS Iron Forge Beta"
    WriteRegStr HKCU "${KEY}" "DisplayVersion" "0.1.16"
    WriteRegStr HKCU "${KEY}" "Publisher" "ROTWORKS Software"
    WriteRegStr HKCU "${KEY}" "DisplayIcon" "$INSTDIR\ROTWORKS.exe"
    WriteRegStr HKCU "${KEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
    WriteRegDWORD HKCU "${KEY}" "NoModify" 1
    WriteRegDWORD HKCU "${KEY}" "NoRepair" 1
  ${EndIf}
  IfErrors failed
  Goto done
failed:
  SetErrorLevel 1
  Abort "Setup could not complete. Close ROTWORKS and retry."
done:
SectionEnd
Section "Uninstall"
  SetShellVarContext current
  IfFileExists "$INSTDIR\ironforge-beta.marker" +2
  Abort
  Delete "$INSTDIR\ROTWORKS.exe"
  IfFileExists "$INSTDIR\ROTWORKS.exe" 0 +2
  Abort "Close ROTWORKS before uninstalling."
  !include "payload.nsh"
  ${If} $INSTDIR == "$LOCALAPPDATA\Programs\ROTWORKS Iron Forge Beta"
    Delete "$SMPROGRAMS\ROTWORKS Iron Forge Beta.lnk"
    DeleteRegKey HKCU "${KEY}"
  ${EndIf}
  Delete "$INSTDIR\ironforge-beta.marker"
  Delete "$INSTDIR\Uninstall.exe"
  RMDir "$INSTDIR"
SectionEnd
