; Ensure running Mama desktop & Python sidecar processes release locked DLLs
; (VCOMP140.DLL, MSVCP140_1.dll, python312.dll) before NSIS extracts an update.
!macro NSIS_HOOK_PREINSTALL
  nsExec::ExecToLog 'taskkill /F /T /IM voice-agent-backend.exe'
  nsExec::ExecToLog 'taskkill /F /T /IM voice-agent-desktop.exe'
  Sleep 500
!macroend

!macro NSIS_HOOK_PREUNINSTALL
  nsExec::ExecToLog 'taskkill /F /T /IM voice-agent-backend.exe'
  nsExec::ExecToLog 'taskkill /F /T /IM voice-agent-desktop.exe'
  Sleep 400
!macroend
