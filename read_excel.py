from pathlib import Path
from openpyxl import load_workbook
from zipfile import BadZipFile


def main():
    print("\n=== Excel Automation Connector ===")

    file_path = input("\nEnter your Excel file path: ").strip().strip('"')
    path = Path(file_path)

    # Step 1: Verify the file
    if not path.exists() or not path.is_file():
        print("ERROR: File not found. Check the file path.")
        return

    if path.suffix.lower() not in [".xlsx", ".xlsm"]:
        print("ERROR: Please provide an .xlsx or .xlsm Excel file.")
        return

    # Step 2: Open and verify the Excel workbook
    try:
        workbook = load_workbook(path, read_only=True, data_only=False)
    except (BadZipFile, OSError, ValueError, KeyError):
        print("ERROR: This is not a valid or readable Excel workbook.")
        return
    except Exception as error:
        print(f"ERROR: Unable to open file: {error}")
        return

    try:
        sheet = workbook.active

        if sheet.max_row < 1 or sheet.max_column < 1:
            print("ERROR: The worksheet is empty.")
            return

        headers = [
            str(cell.value).strip() if cell.value is not None else ""
            for cell in sheet[1]
        ]

        if not any(headers):
            print("ERROR: Column headings are missing in the first row.")
            return

        print(f"\nExcel file verified: {path.name}")
        print(f"Worksheet: {sheet.title}")

        # Step 3: Display all column headings
        print("\nAvailable columns:")
        for index, header in enumerate(headers, start=1):
            print(f"{index}. {header if header else '[Unnamed column]'}")

        # Step 4: Identify the consignment number column
        consignment_column = input(
            "\nEnter the consignment number column name: "
        ).strip()

        matches = [
            index for index, header in enumerate(headers)
            if header.casefold() == consignment_column.casefold()
        ]

        if len(matches) != 1:
            print("ERROR: Column not found or duplicate column headings.")
            return

        consignment_index = matches[0]

        # Step 5: Find columns containing empty cells
        empty_columns = []

        for column_index, header in enumerate(headers):
            if not header or column_index == consignment_index:
                continue

            for row_number in range(2, sheet.max_row + 1):
                consignment_number = sheet.cell(
                    row=row_number,
                    column=consignment_index + 1
                ).value

                cell_value = sheet.cell(
                    row=row_number,
                    column=column_index + 1
                ).value

                valid_number = (
                    consignment_number is not None
                    and str(consignment_number).strip() != ""
                )

                is_empty = (
                    cell_value is None
                    or (
                        isinstance(cell_value, str)
                        and cell_value.strip() == ""
                    )
                )

                if valid_number and is_empty:
                    empty_columns.append(header)
                    break

        if not empty_columns:
            print("\nNo empty cells found in other columns.")
            return

        print("\nColumns containing empty cells:")
        for index, column in enumerate(empty_columns, start=1):
            print(f"{index}. {column}")

        # Step 6: Ask the user which columns to automate
        selection = input(
            "\nEnter the column names you want to automate, "
            "separated by commas: "
        ).strip()

        selected_names = [
            name.strip()
            for name in selection.split(",")
            if name.strip()
        ]

        if not selected_names:
            print("No columns selected.")
            return

        selected_columns = []

        for name in selected_names:
            matches = [
                column for column in empty_columns
                if column.casefold() == name.casefold()
            ]

            if len(matches) != 1:
                print(f"ERROR: '{name}' is not an available empty column.")
                return

            if matches[0] not in selected_columns:
                selected_columns.append(matches[0])

        # Step 7: Display the exact empty cells selected
        print("\nSelected columns for automation:")
        for column in selected_columns:
            print(f"- {column}")

        print("\nEmpty cells to be filled:")

        for row_number in range(2, sheet.max_row + 1):
            consignment_number = sheet.cell(
                row=row_number,
                column=consignment_index + 1
            ).value

            if (
                consignment_number is None
                or str(consignment_number).strip() == ""
            ):
                continue

            row_empty_columns = []

            for column in selected_columns:
                column_index = headers.index(column) + 1
                cell_value = sheet.cell(
                    row=row_number,
                    column=column_index
                ).value

                if cell_value is None or (
                    isinstance(cell_value, str)
                    and cell_value.strip() == ""
                ):
                    row_empty_columns.append(column)

            if row_empty_columns:
                print(
                    f"{consignment_number}: "
                    f"{', '.join(row_empty_columns)}"
                )

        print("\nExcel verification and column selection completed.")
        print("The original Excel file has not been modified.")
        print("Website automation will be implemented next.")

    finally:
        workbook.close()


if __name__ == "__main__":
    main()
    