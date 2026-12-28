import re
from pathlib import Path

INPUT_FILE = "dtdc_tracking_result.txt"

if not Path(INPUT_FILE).exists():
    print(f"Error: {INPUT_FILE} not found.")
    print("First run browser_test.py to generate the tracking result.")
    raise SystemExit

with open(INPUT_FILE, "r", encoding="utf-8") as file:
    text = file.read()

# Split the page into individual shipment sections.
# Each section begins with "Shipment no".
sections = re.split(r"(?=Shipment no\s*)", text, flags=re.IGNORECASE)

shipments = []

for section in sections:
    if not re.search(r"Shipment no", section, re.IGNORECASE):
        continue

    shipment_match = re.search(
        r"Shipment no\s*\n\s*([A-Z0-9]+)(?:\s*\[Invalid\])?",
        section,
        re.IGNORECASE
    )

    reference_match = re.search(
        r"Reference No\.\s*\n\s*(\S+)",
        section,
        re.IGNORECASE
    )

    date_match = re.search(
        r"EDD/REDD\s*\n\s*(\S+(?:\s+\d{1,2},\s+\d{4})?)",
        section,
        re.IGNORECASE
    )

    status_match = re.search(
        r"Current Status\s*\n\s*([^\n]+)",
        section,
        re.IGNORECASE
    )

    if not shipment_match:
        continue

    shipment_number = shipment_match.group(1).strip()
    reference_number = reference_match.group(1).strip() if reference_match else "N/A"
    expected_date = date_match.group(1).strip() if date_match else "N/A"
    status = status_match.group(1).strip() if status_match else "Not Displayed"

    # Invalid shipments must not be treated as valid tracking records.
    is_invalid = bool(
        re.search(r"\[Invalid\]", section, re.IGNORECASE)
        or re.search(r"\bInvalid\b", status, re.IGNORECASE)
    )

    if is_invalid:
        status = "Invalid"

    shipments.append({
        "Shipment Number": shipment_number,
        "Reference Number": reference_number,
        "Expected Delivery Date": expected_date,
        "Current Status": status
    })

print("\n" + "=" * 70)
print("             STRUCTURED DTDC TRACKING RESULTS")
print("=" * 70)

if not shipments:
    print("No shipment records could be extracted.")
else:
    for index, shipment in enumerate(shipments, start=1):
        print(f"\nShipment {index}")
        print("-" * 35)

        for field, value in shipment.items():
            print(f"{field}: {value}")

print("\n" + "=" * 70)
print(f"Total records extracted: {len(shipments)}")
print("=" * 70)

input("\nPress Enter to exit...")