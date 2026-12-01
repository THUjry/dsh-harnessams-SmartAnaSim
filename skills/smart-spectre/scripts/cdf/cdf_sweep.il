;; cdf_sweep.il -- sweep the driven parameters over a grid in ONE dbAccess
;; process and write a TSV. Process startup and the kit's libInit.il are paid
;; once and every further grid point costs milliseconds -- never spawn one
;; process per point. Values are printed in SKILL literal form (quoted
;; strings); parse the TSV with a quote-aware reader.
;; Carrier: dbAccess -load cdf_sweep.il, run from the scratch directory
;; holding the cds.lib. The artError stub below is mandatory for grid work:
;; without it an out-of-range input aborts the callback and the row silently
;; carries stale derived values. Keep the swept ranges inside the kit's
;; limits and away from the exact parameter minimum.

libName  = "tsmcN65"
cellName = "nch"
outPath  = "./cdf_sweep.tsv"

;; Fixed parameters, set once before the grid (include the kit's
;; callback-enable switch; values below are examples).
fixed = list(
  list("wpeflag" "auto")
  list("l"       "100n")
)

;; Swept parameters, outermost first; each entry is a name plus its value
;; list. The TSV columns follow this order, then the read-back list.
swept = list(
  list("w"       list("1u"))
  list("fingers" list("1" "2" "4" "8" "16"))
)

readBack = list("wf" "sca" "scb" "scc" "ad" "as" "pd" "ps")

nrows = 0

;; Stub: same contract as cdf_call.il.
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

procedure(emitRow(cdf port row)
  let((first p)
    foreach(pair row
      setAndCall(cdf car(pair) cadr(pair)))
    first = t
    foreach(pair row
      if(first then first = nil else fprintf(port "\t"))
      fprintf(port "%L" cadr(pair)))
    foreach(nm readBack
      fprintf(port "\t")
      p = cdfFindParamByName(cdf nm)
      if(p then fprintf(port "%L" p~>value)
           else fprintf(port "<missing>")))
    fprintf(port "\n")
    nrows = nrows + 1)
  t)

procedure(sweepRecurse(cdf port swept row)
  if(swept == nil
    then emitRow(cdf port row)
    else let((entry name values rest)
      entry  = car(swept)
      name   = car(entry)
      values = cadr(entry)
      rest   = cdr(swept)
      foreach(v values
        sweepRecurse(cdf port rest append(row list(list(name v))))))))

;; --- main
ddGetObj(libName)                            ; first library access -> libInit.il
cdf = cdfGetBaseCellCDF(ddGetObj(libName cellName))
unless(cdf
  printf("*Error* %s/%s has no base CDF\n" libName cellName)
  exit(1))
seedCDF(cdf)
cdfgData = cdf
port = outfile(outPath)
unless(port
  printf("*Error* cannot open %s for write\n" outPath)
  exit(1))
let((first)
  first = t
  foreach(entry swept
    if(first then first = nil else fprintf(port "\t"))
    fprintf(port "%s" car(entry)))
  foreach(nm readBack
    fprintf(port "\t%s" nm))
  fprintf(port "\n"))
foreach(pair fixed
  setAndCall(cdf car(pair) cadr(pair)))
sweepRecurse(cdf port swept nil)
close(port)
printf("cdf_sweep: %d rows -> %s\n" nrows outPath)
exit()
