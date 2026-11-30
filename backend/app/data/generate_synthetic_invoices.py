from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def make_png(path: Path, lines: list[str]) -> None:
    img = Image.new("RGB", (1200, 800), "white")
    d = ImageDraw.Draw(img)
    font = ImageFont.load_default()
    y = 40
    for line in lines:
        d.text((40, y), line, fill="black", font=font)
        y += 36
    img.save(path)


def make_simple_pdf(path: Path, lines: list[str]) -> None:
    # Minimal valid single-page PDF with visible text for pypdf extraction.
    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    text_ops = ["BT", "/F1 14 Tf", "50 780 Td", "16 TL"]
    for i, line in enumerate(lines):
        if i == 0:
            text_ops.append(f"({esc(line)}) Tj")
        else:
            text_ops.append(f"T* ({esc(line)}) Tj")
    text_ops.append("ET")
    stream = "\n".join(text_ops).encode("latin-1", "ignore")
    objects: list[bytes] = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = [0]
    for i, obj in enumerate(objects, start=1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n".encode())
        out.extend(obj)
        out.extend(b"\nendobj\n")
    xref = len(out)
    out.extend(f"xref\n0 {len(objects)+1}\n0000000000 65535 f \n".encode())
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(objects)+1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    path.write_bytes(out)


def main() -> None:
    out = Path(__file__).resolve().parent / "synthetic_invoices"
    out.mkdir(parents=True, exist_ok=True)
    invoices = [
        ["SYNTHETIC DEMO INVOICE - NOT REAL", "Supplier: Shree Besan Suppliers", "GSTIN: 23AAAAA0000A1Z5", "Invoice No: SYN-001", "Date: 2026-11-01", "Item: Besan 50kg x 72 = 3600", "Amount: 3600", "GST: 648"],
        ["SYNTHETIC DEMO INVOICE - NOT REAL", "Supplier: Malwa Oil Traders", "GSTIN: 23BBBBB0000B1Z5", "Invoice No: SYN-002", "Date: 2026-11-03", "Item: Edible Oil 20L x 140 = 2800", "Amount: 2800", "GST: 504"],
        ["SYNTHETIC DEMO INVOICE - NOT REAL", "Supplier: Indore Packaging Works", "GSTIN: 23CCCCC0000C1Z5", "Invoice No: SYN-003", "Date: 2026-11-05", "Item: Pouches 1000 x 2 = 2000", "Amount: 2000", "GST: 360"],
        ["SYNTHETIC DEMO INVOICE - NOT REAL", "Supplier: Narmada Spices", "GSTIN: 23DDDDD0000D1Z5", "Invoice No: SYN-004", "Date: 2026-11-07", "Item: Chilli Powder 10kg x 300 = 3000", "Amount: 3000", "GST: 540"],
        ["SYNTHETIC DEMO INVOICE - NOT REAL", "Supplier: MP Transport Co", "GSTIN: 23EEEEE0000E1Z5", "Invoice No: SYN-005", "Date: 2026-11-09", "Item: Freight Service = 1500", "Amount: 1500", "GST: 270"],
    ]
    for i, lines in enumerate(invoices, start=1):
        make_png(out / f"invoice_{i}.png", lines)
        (out / f"invoice_{i}.png.txt").write_text("\n".join(lines), encoding="utf-8")
        if i <= 2:
            make_simple_pdf(out / f"invoice_{i}.pdf", lines)
            (out / f"invoice_{i}.pdf.txt").write_text("\n".join(lines), encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
