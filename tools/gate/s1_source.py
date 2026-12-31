"""Deterministic synthetic terms, never an archived insurance source."""
QUOTE = "시험 전용 조항. 사고가 발생하고 제외 조건이 없으면 5,000,000원을 지급한다."


def source_pdf():
    # The clause box encloses the line at y=31 in PDF top-left points.
    line = QUOTE.encode("utf-16-be").hex().encode()
    stream = b"BT /F 7.2 Tf 12.5 761 Td <" + line + b"> Tj ET"
    kids = b" ".join(b"%d 0 R" % i for i in range(6, 20))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [" + kids + b"] /Count 14 /MediaBox [0 0 612 792] >>",
        b"<< /Type /Font /Subtype /Type0 /BaseFont /HYSMyeongJo-Medium /Encoding /UniKS-UCS2-H /DescendantFonts [4 0 R] >>",
        b"<< /Type /Font /Subtype /CIDFontType0 /BaseFont /HYSMyeongJo-Medium "
        b"/CIDSystemInfo << /Registry (Adobe) /Ordering (Korea1) /Supplement 2 >> >>",
        b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
    ]
    for page in range(1, 15):
        resources = b"/Resources << /Font << /F 3 0 R >> >> /Contents 5 0 R" if page == 12 else b""
        objects.append(b"<< /Type /Page /Parent 2 0 R " + resources + b" >>")
    data = b"%PDF-1.4\n"
    offsets = []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += b"%d 0 obj\n" % i + obj + b"\nendobj\n"
    start = len(data)
    data += b"xref\n0 20\n0000000000 65535 f \n"
    for offset in offsets:
        data += b"%010d 00000 n \n" % offset
    return data + b"trailer << /Root 1 0 R /Size 20 >>\nstartxref\n%d\n%%%%EOF\n" % start
