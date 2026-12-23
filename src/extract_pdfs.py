# src/extract_pdfs.py
# Run: python3 src/extract_pdfs.py
import email, pathlib

SRC = pathlib.Path("data-sheet")
OUT = pathlib.Path("data-sheet-extracted")
OUT.mkdir(exist_ok=True)

for f in SRC.glob("*.pdf"):
    with open(f, "rb") as fh:
        msg = email.message_from_bytes(fh.read())
    
    for part in msg.walk():
        ct = part.get_content_type()
        if ct == "application/pdf":
            payload = part.get_payload(decode=True)
            if payload:
                out_file = OUT / f.replace(".pdf", "") + "_extracted.pdf"
                out_file.write_bytes(payload)
                print(f"✅ {out_file} ({len(payload)} bytes)")
                break
    else:
        print(f"⚠️  No PDF found in: {f.name}")

print(f"\nDone → {OUT}/")   