;; cdf_call.il -- invoke the CDF callbacks of one cell headlessly (one point).
;; No instance, no GUI, no CIW: the Base CDF is seeded, cdfgData is bound to
;; it, the driven parameters are set in order, and each driver's callback is
;; invoked straight from its own dump-table entry (evalstring of the callback
;; field). Values live in process memory only -- never cdfSaveCDF.
;; Carrier: dbAccess -load cdf_call.il, run from the scratch directory
;; holding the cds.lib. printf output lands in the -log file (and,
;; version-dependent, in the redirected stream) -- there is no reliable
;; stdout; read the printed line from there.

libName  = "tsmcN65"
cellName = "nch"

;; Driven parameters, in invocation order. Names, value spelling and types
;; come from the cdf_dump.il table; include the kit's callback-enable switch.
;; Values below are examples -- replace them with your point.
driven = list(
  list("wpeflag"  "auto")
  list("w"        "1u")
  list("fingers"  "4")
  list("l"        "100n")
)

;; Derived parameters to read back after the callbacks ran.
readBack = list("wf" "sca" "scb" "scc" "ad" "as" "pd" "ps")

;; Stub: dbAccess has no art* layer. Without the stub, an out-of-range input
;; aborts the callback and the derived values silently stay stale.
unless(getd('artError)
  procedure(artError(@rest args)
    printf("ART-CLAMP %L\n" args)
    nil))

procedure(seedCDF(cdf)
  foreach(p cdf~>parameters
    when(p~>value == nil p~>value = p~>defValue))
  t)

procedure(setAndCall(cdf name value)
  let((p rc)
    p = cdfFindParamByName(cdf name)
    unless(p
      printf("*Error* no CDF param '%s'\n" name)
      return(nil))
    p~>value = value
    when(p~>callback
      rc = errset(evalstring(p~>callback) t)
      unless(rc
        printf("*Error* callback failed for '%s'\n" name)))
    t))

;; --- main
ddGetObj(libName)                            ; first library access -> libInit.il
cdf = cdfGetBaseCellCDF(ddGetObj(libName cellName))
unless(cdf
  printf("*Error* %s/%s has no base CDF\n" libName cellName)
  exit(1))
seedCDF(cdf)
cdfgData = cdf                               ; bind the global the callbacks read
foreach(pair driven
  setAndCall(cdf car(pair) cadr(pair)))
printf("point:")
foreach(nm readBack
  let((p)
    p = cdfFindParamByName(cdf nm)
    if(p then printf(" %s=%L" nm p~>value)
         else printf(" %s=<missing>" nm))))
printf("\n")
exit()
