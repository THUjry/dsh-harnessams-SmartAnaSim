;; cdf_dump.il -- dump the Base CDF parameter table of one cell (read-only).
;; Carrier: dbAccess -load cdf_dump.il, run from the scratch directory that
;; holds the cds.lib defining the target library. Only if the script ever
;; grows sch*/le*/ge*/hi* calls, switch the carrier to
;;   virtuoso -nocdsinit -nograph -restore cdf_dump.il -log cdf_dump.log
;; Read-only: nothing is written back to the library. ddGetObj performs the
;; first library access, which loads the kit's libInit.il -- the callbacks
;; only exist after it, so keep ddGetObj first.
;; The table is the authority for parameter names, types, callback spelling
;; and editable fields -- set the variables below from it. If your fprintf
;; rejects %L, pre-format each field with sprintf(nil "%L" x) and print %s.

libName  = "tsmcN65"          ; target library (as defined in cds.lib)
cellName = "nch"              ; target cell
outPath  = "./cdf_dump.tsv"   ; output table, one row per CDF parameter

procedure(cdfDump(libName cellName outPath)
  let((cellId cdf port n)
    cellId = ddGetObj(libName cellName)
    unless(cellId
      printf("*Error* cell %s/%s not found\n" libName cellName)
      return(nil))
    cdf = cdfGetBaseCellCDF(cellId)
    unless(cdf
      printf("*Error* %s/%s has no base CDF\n" libName cellName)
      return(nil))
    port = outfile(outPath)
    unless(port
      printf("*Error* cannot open %s for write\n" outPath)
      return(nil))
    fprintf(port "name\ttype\tdefValue\tcallback\teditable\tprompt\n")
    n = 0
    foreach(p cdf~>parameters
      fprintf(port "%s\t%s\t%L\t%L\t%L\t%L\n"
              p~>name p~>paramType p~>defValue
              p~>callback p~>editable p~>prompt)
      n = n + 1)
    close(port)
    printf("cdf_dump: %d params -> %s\n" n outPath)
    n))

cdfDump(libName cellName outPath)
exit()
