; Ensure running Mama desktop & Python sidecar processes release locked DLLs
; (vcruntime140.dll, VCOMP140.DLL, MSVCP140_1.dll, python312.dll) before NSIS extracts an update.
!macro NSIS_HOOK_PREINSTALL
  nsExec::ExecToLog '"$SYSDIR\taskkill.exe" /F /T /IM voice-agent-backend.exe'
  Sleep 800
  nsExec::ExecToLog '"$SYSDIR\taskkill.exe" /F /T /IM voice-agent-backend.exe'
  nsExec::ExecToLog '"$SYSDIR\taskkill.exe" /F /T /IM voice-agent-desktop.exe'
  Sleep 1200
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  nsExec::ExecToLog '"$SYSDIR\taskkill.exe" /F /T /IM voice-agent-backend.exe'
  Sleep 500
  nsExec::ExecToLog '"$SYSDIR\taskkill.exe" /F /T /IM voice-agent-desktop.exe'
  Sleep 800
!macroend

; Clean uninstall wipes old analytics/session SQLite so a fresh reinstall starts with "No data yet"
!macro NSIS_HOOK_POSTUNINSTALL
  Delete "$LOCALAPPDATA\VoiceAgentDesktop\config.sqlite"
  Delete "$LOCALAPPDATA\VoiceAgentDesktop\config.sqlite-wal"
  Delete "$LOCALAPPDATA\VoiceAgentDesktop\config.sqlite-shm"
!macroend
