;; ============================================================================
;; CAD Guardian Template: Safe Surgical Copy (Zero OCS 210 Entity Loss!)
;; Uses native AutoCAD WCS Window selection `(ssget "_W" ...)` + `COPYMODE=1`
;; + `CMDACTIVE` bit-1 mask (safe inside accoreconsole `/s` scripts!).
;; ============================================================================

(vl-load-com)

(defun cg-safe-copy-window (p1 p2 dx dy sentinel-path / *error* acad old-cm old-os ss-src ss-dst cnt-src cnt-dst fh dst-p1 dst-p2)
  (setq old-cm (getvar "COPYMODE"))
  (setq old-os (getvar "OSMODE"))

  (defun *error* (err)
    (if old-cm (setvar "COPYMODE" old-cm))
    (if old-os (setvar "OSMODE" old-os))
    (setq fh (open sentinel-path "w"))
    (if fh
      (progn
        (write-line "STATUS=ERROR" fh)
        (write-line (strcat "ERR=" (if err err "unknown")) fh)
        (close fh)
      )
    )
    (princ)
  )

  ;; Zoom slightly wider than source window so `(ssget "_W")` sees 100% of entities
  (setq acad (vlax-get-acad-object))
  (vla-ZoomWindow
    acad
    (vlax-3d-point (list (- (car p1) 2000.0) (- (cadr p1) 2000.0) 0.0))
    (vlax-3d-point (list (+ (car p2) 2000.0) (+ (cadr p2) 2000.0) 0.0))
  )

  ;; Native WCS Window selection: AutoCAD C++ engine preserves ALL OCS 210=(0 0 -1)
  ;; mirrored INSERT blocks, ARCs, CIRCLEs, ELLIPSEs, LWPOLYLINEs, HATCHes, and proxies!
  (setq ss-src (ssget "_W" p1 p2 '((410 . "Model"))))
  (setq cnt-src (if ss-src (sslength ss-src) 0))

  (if (> cnt-src 0)
    (progn
      (setvar "OSMODE" 0)
      (setvar "COPYMODE" 1) ;; Force single-copy mode
      (command "_.COPY" ss-src "" "_non" '(0.0 0.0 0.0) "_non" (list (float dx) (float dy) 0.0))
      ;; CRITICAL: Mask ONLY bit 1 (ordinary command active), NEVER `(> (getvar "CMDACTIVE") 0)`!
      ;; Bit 4 is ALWAYS set inside accoreconsole `/s` scripts.
      (while (= 1 (logand (getvar "CMDACTIVE") 1))
        (command "")
      )
    )
  )

  ;; Restore system variables
  (setvar "COPYMODE" old-cm)
  (setvar "OSMODE" old-os)

  ;; Verify destination window entity count in WCS
  (setq dst-p1 (list (+ (car p1) dx) (+ (cadr p1) dy)))
  (setq dst-p2 (list (+ (car p2) dx) (+ (cadr p2) dy)))
  (vla-ZoomWindow
    acad
    (vlax-3d-point (list (- (car dst-p1) 2000.0) (- (cadr dst-p1) 2000.0) 0.0))
    (vlax-3d-point (list (+ (car dst-p2) 2000.0) (+ (cadr dst-p2) 2000.0) 0.0))
  )
  (setq ss-dst (ssget "_W" dst-p1 dst-p2 '((410 . "Model"))))
  (setq cnt-dst (if ss-dst (sslength ss-dst) 0))

  ;; Write verification sentinel
  (setq fh (open sentinel-path "w"))
  (if fh
    (progn
      (write-line (if (= cnt-src cnt-dst) "STATUS=OK" "STATUS=COUNT_MISMATCH") fh)
      (write-line (strcat "SRC_COUNT=" (itoa cnt-src)) fh)
      (write-line (strcat "DST_COUNT=" (itoa cnt-dst)) fh)
      (close fh)
    )
  )
  (list cnt-src cnt-dst)
)
