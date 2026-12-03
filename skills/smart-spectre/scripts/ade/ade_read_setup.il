;; ade_read_setup.il -- read-only dump of one ADE Maestro (ADE Assembler)
;; session into a "[probe] value" text report. Nothing is saved, run or
;; modified. This is the FALLBACK track: read the on-disk files first with
;; ade_read_setup.py (no Virtuoso needed) and load this script only when a
;; Maestro window is already open and its UNSAVED edits matter -- never start
;; a process just to read a setup.
;; Carrier: load() it in the CIW of the running Virtuoso:
;;   load("/abs/path/ade_read_setup.il")
;; Output: one "[probe] value" line per probe (the raw SKILL value in %L form
;; -- read it as SKILL, nothing is pre-parsed) and one "[ERROR] probe message"
;; line per probe that failed; a failed probe never stops the dump. Model file
;; paths are printed as basenames only.

mrMode    = "focus"            ; "focus": probe the session of the current window
                              ;         (nothing is opened, nothing is closed)
                              ; "bg":    open lib/cell/view as a background
                              ;         session, probe it, close it (takes the
                              ;         edit lock while open; refused when the
                              ;         view is missing on disk)
mrLib     = "myLib"            ; bg mode only
mrCell    = "myCell"
mrView    = "maestro"
mrOutPath = "./ade_read.txt"   ; relative to the Virtuoso cwd -- prefer an absolute path
mrTests   = nil                ; nil: every test; else list("TRAN" "AC")

;; Basename of a path (model files keep their name, lose their directory).
procedure(mrBase(path)
  let((parts)
    parts = parseString(path "/")
    if(parts nthelem(length(parts) parts) path)))

;; The session of the current window: the ADE window->session binding, with
;; the window's davSession as the fallback.
procedure(mrFocusSession()
  let((w s)
    w = hiGetCurrentWindow()
    when(w
      s = when(isCallable('axlGetWindowSession)
             car(errset(axlGetWindowSession(w))))
      unless(s && stringp(s)
        s = car(errset(w->davSession))))
    when(s && stringp(s) s)))

;; One probe = one report line. The thunk runs under errset, so an undefined
;; function or a missing slot costs one [ERROR] line, never the dump.
procedure(mrProbe(port label thunk)
  let((res)
    res = errset(funcall(thunk) nil)
    if(res
      fprintf(port "[%s] %L\n" label car(res))
      fprintf(port "[ERROR] %s %L\n" label errset.errset))))

;; The per-test probes. Labels are the SKILL call names. Output records are
;; disembodied property lists: read them with -> (getq), not ~>.
procedure(mrDumpTest(port s test)
  foreach(ana car(errset(maeGetEnabledAnalysis(test ?session s)))
    mrProbe(port sprintf(nil "maeGetAnalysis %s %s" test ana)
            lambda(() maeGetAnalysis(test ana ?session s))))
  mrProbe(port sprintf(nil "maeGetTestOutputs %s" test)
          lambda(() mapcar(lambda((o) list(o->name o->type o->signal o->expression o->plot o->save))
                           maeGetTestOutputs(test ?session s))))
  ;; the env option list without the model file entry, then that entry by basenames
  mrProbe(port sprintf(nil "maeGetEnvOption %s" test)
          lambda(() setof(opt maeGetEnvOption(test ?session s)
                          null(rexMatchp("modelFiles" sprintf(nil "%L" car(opt)))))))
  mrProbe(port sprintf(nil "modelFiles %s (basenames)" test)
          lambda(() mapcar(lambda((mf) list(mrBase(car(mf)) cadr(mf)))
                           maeGetEnvOption(test ?option "modelFiles" ?session s))))
  mrProbe(port sprintf(nil "maeGetSimOption %s" test)
          lambda(() maeGetSimOption(test ?session s)))
  ;; the simulator engine and, for Spectre X, its preset
  mrProbe(port sprintf(nil "engine %s" test)
          lambda(() list(asiGetHighPerformanceOptionVal(maeGetTestSession(test ?session s) 'uniMode)
                         asiGetHighPerformanceOptionVal(maeGetTestSession(test ?session s) 'spectreXPreset)))))

;; prog, not let: the early exits need return.
procedure(mrMain()
  prog((port s tests opened test)
    if(mrMode == "bg" then
        ;; maeOpenSetup would CREATE a missing view -- refuse before touching anything
        unless(ddGetObj(mrLib mrCell mrView)
          printf("*Error* ade_read_setup: %s/%s/%s is not on disk\n" mrLib mrCell mrView)
          return(nil)))
    port = outfile(mrOutPath "w")
    unless(port
      printf("*Error* ade_read_setup: cannot open %s\n" mrOutPath)
      return(nil))
    if(mrMode == "bg" then
        opened = car(errset(maeOpenSetup(mrLib mrCell mrView)))
        unless(opened && stringp(opened)
          close(port)
          printf("*Error* ade_read_setup: maeOpenSetup failed (a window may own the view)\n")
          return(nil))
        s = opened
        fprintf(port "[mode] background session, opened and closed by this script\n")
      else
        s = mrFocusSession()
        unless(s
          close(port)
          printf("*Error* ade_read_setup: the current window holds no ADE session\n")
          return(nil))
        fprintf(port "[mode] focused window\n"))
    mrProbe(port "window title" lambda(() when(hiGetCurrentWindow() hiGetWindowName(hiGetCurrentWindow()))))
    mrProbe(port "maeGetSessions" lambda(() maeGetSessions()))
    mrProbe(port "maeGetSetup" lambda(() maeGetSetup(?session s)))
    foreach(typeName list("corners" "variables" "parameters")
      mrProbe(port sprintf(nil "maeGetSetup %s" typeName) lambda(() maeGetSetup(?session s ?typeName typeName))))
    mrProbe(port "design variables" lambda(() asiGetDesignVarList(asiGetCurrentSession())))
    mrProbe(port "maeGetCurrentRunMode" lambda(() maeGetCurrentRunMode(?session s)))
    mrProbe(port "maeGetJobControlMode" lambda(() maeGetJobControlMode(?session s)))
    tests = mrTests || car(errset(maeGetSetup(?session s)))
    foreach(test tests mrDumpTest(port s test))
    when(opened mrProbe(port "maeCloseSession" lambda(() maeCloseSession(?session s ?forceClose t))))
    close(port)
    printf("ade_read_setup: report -> %s\n" mrOutPath)
    t))

mrMain()
