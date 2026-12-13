"""Watermarked exercise draft, never an official legal demand."""
from fpdf import FPDF

def safe(value): return str(value).encode('latin-1','replace').decode('latin-1')
def preservation(case,camera,window,head):
    pdf=FPDF(); pdf.set_auto_page_break(True,margin=18); pdf.add_page(); pdf.set_font('Helvetica','B',11); pdf.set_text_color(164,45,49); pdf.cell(0,8,'SIMULATION ONLY - NOT A LEGAL ORDER',new_x='LMARGIN',new_y='NEXT'); pdf.set_text_color(26,39,52); pdf.set_font('Helvetica','B',20); pdf.multi_cell(0,10,'Emergency CCTV Footage\nPreservation Request',new_x='LMARGIN',new_y='NEXT'); pdf.ln(3)
    sections=[('Exercise reference',case['id']),('Fictional camera',f"{camera['name']} / {camera['organization']}\nCoordinates: {camera['lat']:.6f}, {camera['lng']:.6f}"),('Requested preservation window (UTC)',f"From: {window['start']}\nTo: {window['end']}\nDVR uncertainty: +/- {window['clock_drift_min']} minutes; anchor uncertainty: +/- {window['anchor_uncertainty_min']} minutes."),('Evidence chain snapshot (SHA-256)',head),('Requested handling','Preserve original fictional footage and associated metadata. Do not alter the source. Record the source, custodian, time zone, clock offset and transfer history. Do not release or contact any real subject. Any real request requires separately verified authority and legal review.'),('Responder contact block','Exercise coordinator: LAST SEEN local demo\nNo real agency, phone number or email is represented.\nAuthorized officer signature: not applicable (simulation).')]
    for title,body in sections:
        pdf.set_font('Helvetica','B',11); pdf.multi_cell(0,6,safe(title),new_x='LMARGIN',new_y='NEXT'); pdf.set_font('Helvetica',size=10); pdf.multi_cell(0,5.6,safe(body),new_x='LMARGIN',new_y='NEXT'); pdf.ln(3)
    return bytes(pdf.output())
