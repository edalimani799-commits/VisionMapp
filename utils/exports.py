"""
CSV / PDF / PRINT buttons that sit above every table (like real school systems).

  CSV   -> opens in Excel or Numbers
  PDF   -> a clean table document
  PRINT -> the same PDF, made for printing (open it and press Cmd + P)

The export always uses the table exactly as it is filtered on the screen.
"""
from datetime import datetime
from io import BytesIO

import streamlit as st


def table_pdf(title, df):
    """Turns a table into a simple PDF with the VisionMapp navy header."""
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    styles = getSampleStyleSheet()
    rows = [list(df.columns)] + df.astype(str).values.tolist()
    rows = [[str(c).encode("latin-1", "ignore").decode("latin-1") for c in r] for r in rows]
    table = Table(rows, repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0F2557")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#F3F5FA")]),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#D5DAE5")),
        ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
    ]))
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), title=f"VisionMapp - {title}")
    doc.build([Paragraph(f"VisionMapp - {title}", styles["Title"]),
               Paragraph(f"Created {datetime.now():%d %B %Y, %H:%M} · {len(df)} rows", styles["Normal"]),
               Spacer(1, 12), table])
    return buffer.getvalue()


def export_buttons(df, name, key):
    """Draws CSV · PDF · PRINT buttons for this table."""
    file = name.lower().replace(" ", "_")
    c1, c2, c3, _ = st.columns([1, 1, 1, 5])
    c1.download_button("📄 CSV", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"visionmapp_{file}.csv", mime="text/csv", key=f"csv_{key}",
                       use_container_width=True)
    try:
        pdf = table_pdf(name, df)
        c2.download_button("📕 PDF", pdf, file_name=f"visionmapp_{file}.pdf", mime="application/pdf",
                           key=f"pdf_{key}", use_container_width=True)
        c3.download_button("🖨️ PRINT", pdf, file_name=f"visionmapp_{file}_print.pdf", mime="application/pdf",
                           key=f"print_{key}", use_container_width=True,
                           help="Downloads a printable PDF. Open it and press Cmd + P.")
    except ImportError:
        c2.caption("PDF needs reportlab")


def paginate(df, key):
    """'Show 10 entries' and page buttons. Returns only the rows for the current page."""
    c1, c2, c3 = st.columns([1, 1, 4])
    size = c1.selectbox("Show entries", [10, 25, 50, 100], key=f"show_{key}")
    pages = max(1, -(-len(df) // size))
    page = c2.number_input("Page", 1, pages, 1, key=f"page_{key}") if pages > 1 else 1
    start = (page - 1) * size
    c3.markdown(f"<div style='padding-top:32px;color:#6B7488;font-size:0.85rem'>Showing "
                f"{min(start + 1, len(df))} to {min(start + size, len(df))} of {len(df)} entries</div>",
                unsafe_allow_html=True)
    return df.iloc[start:start + size]
