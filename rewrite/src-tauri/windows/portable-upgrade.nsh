; The app data directory belongs to the current user. Only save a locator for
; a verified Portable installation, before the standard installer closes it.
!macro NSIS_HOOK_PREINSTALL
  !define TCM_LOCATE_ID ${__LINE__}
  InitPluginsDir
  File /oname=$PLUGINSDIR\tcm-locate.exe "${MAINBINARYSRCPATH}"
  nsExec::ExecToStack '"$PLUGINSDIR\tcm-locate.exe" --locate-portable-upgrade "$EXEPATH"'
  Pop $0
  Pop $1
  ${If} $0 != 0
    MessageBox MB_ICONSTOP|MB_OK "TCM could not verify the old media directory. / 无法确认旧版媒体目录。$\r$\n$1" /SD IDOK
    Abort
  ${EndIf}
  ; The standard passive installer would terminate a same-named process.
  ; Let the owner finish or cancel, and keep the verified source for retry.
  tcm_wait_${TCM_LOCATE_ID}:
    nsis_tauri_utils::FindProcessCurrentUser "${MAINBINARYNAME}.exe"
    Pop $0
    ${If} $0 = 0
      MessageBox MB_RETRYCANCEL|MB_ICONINFORMATION "Exit TCM from its tray menu, then choose Retry. / 请从托盘菜单退出 TCM，再点重试。" /SD IDCANCEL IDRETRY tcm_wait_${TCM_LOCATE_ID}
      Abort
    ${EndIf}
  !undef TCM_LOCATE_ID
!macroend
