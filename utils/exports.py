"""
CSV / PDF / PRINT buttons that sit above every table (like real school systems).

  CSV   -> preview window, then "Download CSV" (opens in Excel or Numbers)
  PDF   -> preview window, then "Download PDF"
  PRINT -> preview window with a Print button (no download needed)

The export always uses the table exactly as it is filtered on the screen.
"""
import html
from datetime import datetime
from io import BytesIO

import streamlit as st


def table_pdf(title, df):
    """Turns a table into a simple PDF with the VisionMap AI navy header."""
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
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), title=f"VisionMap AI - {title}")
    doc.build([Paragraph(f"VisionMap AI - {title}", styles["Title"]),
               Paragraph(f"Created {datetime.now():%d %B %Y, %H:%M} · {len(df)} rows", styles["Normal"]),
               Spacer(1, 12), table])
    return buffer.getvalue()


def _preview_html(title, df, for_print=False):
    """The table as a clean page (same look as the PDF)."""
    head = "".join(f"<th>{html.escape(str(c))}</th>" for c in df.columns)
    body = "".join("<tr>" + "".join(f"<td>{html.escape(str(v))}</td>" for v in row) + "</tr>"
                   for row in df.astype(str).values.tolist())
    button = ('<button onclick="window.print()" class="pbtn">🖨️ Print</button>' if for_print else "")
    return f"""<html><head><style>
    body {{ font-family: Inter, Arial, sans-serif; color:#172033; margin:16px; }}
    h2 {{ color:#0F2557; margin:0 0 4px 0; }} .sub {{ color:#6B7488; font-size:13px; margin-bottom:12px; }}
    table {{ width:100%; border-collapse:collapse; font-size:13px; }}
    th {{ background:#0F2557; color:#FFFFFF; text-align:left; padding:9px 10px; text-transform:uppercase; font-size:11px; }}
    td {{ padding:8px 10px; border-bottom:1px solid #E3E7EF; }} tr:nth-child(even) td {{ background:#F6F8FC; }}
    .pbtn {{ background:#0F2557; color:#FFFFFF; border:none; border-radius:8px; padding:9px 18px; font-size:14px;
             cursor:pointer; margin-bottom:12px; }}
    @media print {{ .pbtn {{ display:none; }} th {{ -webkit-print-color-adjust:exact; print-color-adjust:exact; }} }}
    </style></head><body>{button}<h2>VisionMap AI · {html.escape(title)}</h2>
    <div class="sub">Created {datetime.now():%d %B %Y, %H:%M} · {len(df)} rows</div>
    <table><tr>{head}</tr>{body}</table></body></html>"""


def _show_page(page, height):
    """Shows an HTML page inside the window (st.iframe in new Streamlit, components.html in older)."""
    if hasattr(st, "iframe"):
        st.iframe(page, height=height)
    else:
        import streamlit.components.v1 as components
        components.html(page, height=height, scrolling=True)


@st.dialog("📄 CSV preview", width="large")
def _csv_dialog(df, name, file):
    st.caption("This is how the CSV file looks. It opens in Excel or Numbers.")
    st.dataframe(df, hide_index=True, use_container_width=True)
    st.download_button(":material/download: Download CSV", df.to_csv(index=False).encode("utf-8-sig"),
                       file_name=f"visionmapp_{file}.csv", mime="text/csv", type="primary")


@st.dialog("📕 PDF preview", width="large")
def _pdf_dialog(df, name, file):
    _show_page(_preview_html(name, df), 460)
    try:
        st.download_button(":material/download: Download PDF", table_pdf(name, df), file_name=f"visionmapp_{file}.pdf",
                           mime="application/pdf", type="primary")
    except ImportError:
        st.caption("PDF download needs reportlab.")


@st.dialog("🖨️ Print", width="large")
def _print_dialog(df, name, file):
    st.caption("Press the Print button inside the page. Your computer's print window opens.")
    _show_page(_preview_html(name, df, for_print=True), 500)


def export_buttons(df, name, key):
    """CSV · PDF · PRINT buttons. Each one opens a preview window first;
    the file is only downloaded if you press Download inside the window."""
    file = name.lower().replace(" ", "_")
    c1, c2, c3, _ = st.columns([1, 1, 1, 5])
    if c1.button(":material/description: CSV", key=f"csv_{key}", use_container_width=True):
        _csv_dialog(df, name, file)
    if c2.button(":material/picture_as_pdf: PDF", key=f"pdf_{key}", use_container_width=True):
        _pdf_dialog(df, name, file)
    if c3.button(":material/print: PRINT", key=f"print_{key}", use_container_width=True):
        _print_dialog(df, name, file)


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
