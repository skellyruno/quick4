"""Explicit semantic assertions from native text/control geometry; not OCR."""
import math
def luminance(rgb):
    if len(rgb)!=3 or any(not isinstance(v,int) or isinstance(v,bool) or not 0<=v<=255 for v in rgb): raise ValueError("Expected RGB bytes")
    linear=[v/255/12.92 if v/255<=.04045 else ((v/255+.055)/1.055)**2.4 for v in rgb]
    return sum(a*b for a,b in zip(linear,(.2126,.7152,.0722)))
def contrast(foreground,background):
    a,b=sorted((luminance(foreground),luminance(background)))
    return (b+.05)/(a+.05)
def audit_text(rows):
    findings=[]
    for r in rows:
        if not r.get("visible",True):continue
        name=r["id"]; ratio=contrast(r["foreground"],r["background"])
        minimum=r.get("minimum_contrast",4.5)
        if not isinstance(minimum,(int,float)) or not math.isfinite(minimum) or not 1<=minimum<=21:raise ValueError("Invalid contrast threshold")
        if ratio<minimum:findings.append({"id":name,"kind":"contrast","ratio":ratio,"minimum":minimum})
        # Measured text ink bounds must come from the native renderer.
        x,y,w,h=r["control_bounds"]; a,b,c,d=r["ink_bounds"]
        if min(w,h,c,d)<0 or a<x or b<y or a+c>x+w or b+d>y+h:findings.append({"id":name,"kind":"text-clipping"})
        if "alignment_target" in r:
            expected=r["alignment_target"]; actual=r["alignment_actual"]; tolerance=r.get("alignment_tolerance",2)
            if not all(math.isfinite(v) for v in (expected,actual,tolerance)) or tolerance<0:raise ValueError("Invalid alignment")
            if abs(expected-actual)>tolerance:findings.append({"id":name,"kind":"alignment","delta":actual-expected})
    return {"passed":not findings,"findings":findings,"note":"Explicit declared native text metrics and colors only; not automated OCR or complex textured-background perception."}
