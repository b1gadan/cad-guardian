;; ============================================================================
;; CAD Guardian Template: Pure-VLA + entmakex Batch Drawing (Zero `(command)`)
;; Safe for live COM / cad-mcp SendCommand (prevents 3-min STA COM deadlock).
;; Encode strictly in GBK (cp936) if adding Chinese labels.
;; ============================================================================

(vl-load-com)

(defun cg-ensure-linetype (doc lt-name / lts)
  (setq lts (vla-get-Linetypes doc))
  (if (vl-catch-all-error-p (vl-catch-all-apply 'vla-Item (list lts lt-name)))
    (vl-catch-all-apply 'vla-Load (list lts lt-name "acadiso.lin"))
  )
)

(defun cg-ensure-layer (doc name aci lt-name lw / lays lay)
  ;; lw must be valid DXF enum (e.g. acLnWt015, acLnWt025, acLnWt050, acLnWt070)
  (setq lays (vla-get-Layers doc))
  (setq lay
    (if (vl-catch-all-error-p (vl-catch-all-apply 'vla-Item (list lays name)))
      (vla-Add lays name)
      (vla-Item lays name)
    )
  )
  (vla-put-Color lay aci)
  (if (and lt-name (/= lt-name "Continuous"))
    (progn
      (cg-ensure-linetype doc lt-name)
      (vl-catch-all-apply 'vla-put-Linetype (list lay lt-name))
    )
  )
  (if lw (vl-catch-all-apply 'vla-put-Lineweight (list lay lw)))
  lay
)

(defun cg-ensure-text-style (doc style-name font-family / styles st)
  ;; Pure VLA font setup avoids localized -STYLE prompt hangs
  (setq styles (vla-get-TextStyles doc))
  (setq st
    (if (vl-catch-all-error-p (vl-catch-all-apply 'vla-Item (list styles style-name)))
      (vla-Add styles style-name)
      (vla-Item styles style-name)
    )
  )
  ;; SetFont args: TypeFace Bold Italic CharSet PitchAndFamily
  ;; CharSet 134 = GB2312_CHARSET for Simplified Chinese TrueType fonts
  (vl-catch-all-apply 'vla-SetFont (list st font-family :vlax-false :vlax-false 134 0))
  st
)

(defun cg-purge-layer-entities (layer-name / ss i ent del-cnt)
  ;; Idempotent cleanup: wipe only entities owned by our output layer before redraw
  (setq del-cnt 0)
  (setq ss (ssget "X" (list (cons 8 layer-name) '(410 . "Model"))))
  (if ss
    (progn
      (setq i 0)
      (repeat (sslength ss)
        (setq ent (ssname ss i))
        (if (entdel ent) (setq del-cnt (1+ del-cnt)))
        (setq i (1+ i))
      )
    )
  )
  del-cnt
)

(defun cg-make-lwpoly (layer pts closed width / elist p)
  ;; ByLayer color (omit group 62); pts = list of (x y)
  (setq elist
    (list
      '(0 . "LWPOLYLINE")
      '(100 . "AcDbEntity")
      '(410 . "Model")
      (cons 8 layer)
      '(100 . "AcDbPolyline")
      (cons 90 (length pts))
      (cons 70 (if closed 1 0))
      (cons 43 (if width (float width) 0.0))
    )
  )
  (foreach p pts
    (setq elist (append elist (list (cons 10 (list (float (car p)) (float (cadr p)))))))
  )
  (entmakex elist)
)

(defun cg-make-text (layer style txt x y h rot / )
  (entmakex
    (list
      '(0 . "TEXT")
      '(100 . "AcDbEntity")
      '(410 . "Model")
      (cons 8 layer)
      '(100 . "AcDbText")
      (cons 10 (list (float x) (float y) 0.0))
      (cons 40 (float h))
      (cons 1 txt)
      (cons 50 (if rot (float rot) 0.0))
      (cons 7 style)
      '(72 . 1)
      '(73 . 2)
      (cons 11 (list (float x) (float y) 0.0))
    )
  )
)

(defun cg-write-sentinel (path status msg / fh)
  (setq fh (open path "w"))
  (if fh
    (progn
      (write-line (strcat "STATUS=" status) fh)
      (write-line (strcat "DWGNAME=" (getvar "DWGNAME")) fh)
      (write-line (strcat "DETAIL=" msg) fh)
      (close fh)
    )
  )
)

(defun c:CG_PURE_VLA_DEMO (/ *error* acad doc sentinel created)
  (setq sentinel "C:/temp/cg_batch_sentinel.txt")
  (defun *error* (err)
    (cg-write-sentinel sentinel "ERROR" (if err err "unknown"))
    (princ)
  )

  (setq acad (vlax-get-acad-object))
  (setq doc  (vla-get-ActiveDocument acad))
  (setvar "LTSCALE" 1000.0)

  ;; 1. Setup layers and Chinese text style via pure VLA
  (cg-ensure-layer doc "CG-OUTLINE" 7 "Continuous" acLnWt050)
  (cg-ensure-layer doc "CG-BASEMENT" 8 "DASHED" acLnWt018)
  (cg-ensure-layer doc "CG-TEXT" 7 "Continuous" acLnWt015)
  (cg-ensure-text-style doc "HZ_SIMFANG" "FangSong")

  ;; 2. Idempotent cleanup of script-owned layers
  (cg-purge-layer-entities "CG-OUTLINE")
  (cg-purge-layer-entities "CG-BASEMENT")
  (cg-purge-layer-entities "CG-TEXT")

  ;; 3. Draw sample geometry using entmakex (fast, zero command-line hangs)
  (setq created 0)
  (if (cg-make-lwpoly "CG-OUTLINE" '((0.0 0.0) (30000.0 0.0) (30000.0 15000.0) (0.0 15000.0)) T 0.0)
    (setq created (1+ created))
  )
  (if (cg-make-lwpoly "CG-BASEMENT" '((-5000.0 -5000.0) (35000.0 -5000.0) (35000.0 20000.0) (-5000.0 20000.0)) T 0.0)
    (setq created (1+ created))
  )
  (if (cg-make-text "CG-TEXT" "HZ_SIMFANG" "BUILDING-A 30.0m x 15.0m" 15000.0 7500.0 1200.0 0.0)
    (setq created (1+ created))
  )

  ;; 4. Pure VLA zoom & regen, then write sentinel
  (vla-ZoomExtents acad)
  (vla-Regen doc acActiveViewport)
  (cg-write-sentinel sentinel "OK" (strcat "CREATED=" (itoa created)))
  (princ)
)
