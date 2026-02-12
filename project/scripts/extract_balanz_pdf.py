import argparse
import logging
import re
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import pdfplumber


SECTIONS = ["Acciones", "Bonos", "Cedears"]
logging.getLogger("pdfminer").setLevel(logging.ERROR)


def parse_number_ar(value: str) -> float:
    s = value.strip().replace("$", "").replace(" ", "")
    if not s:
        return 0.0
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
        return float(s)
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+", s):
        return float(s.replace(".", ""))
    return float(s)


def to_iso_date(ddmmyyyy: str) -> str:
    day, month, year = ddmmyyyy.split("/")
    return f"{year}-{month}-{day}"


def resolve_input_path(input_arg: Optional[str], repo_root: Path) -> Path:
    if input_arg:
        p = Path(input_arg)
        if not p.is_absolute():
            p = repo_root / p
        if not p.exists():
            raise FileNotFoundError(f"Input PDF not found: {p}")
        return p

    default_pdf = repo_root / "ResumenDeCuenta.pdf"
    if default_pdf.exists():
        return default_pdf

    pdfs = sorted(repo_root.glob("*.pdf"))
    if not pdfs:
        raise FileNotFoundError("No PDF found. Pass --input or place a PDF in repo root.")
    return pdfs[0]


def symbol_to_currency(symbol: str) -> str:
    return "ARS" if symbol == "$" else "USD"


def parse_summary(page0_text: str) -> dict[str, Any]:
    lines = page0_text.splitlines()

    account_name = None
    report_date = None
    comitente = None

    total_cartera = None
    total_cartera_currency = None
    total_acciones = None
    total_acciones_currency = None
    total_bonos = None
    total_bonos_currency = None
    total_cedears = None
    total_cedears_currency = None

    caja_pesos_ars = None
    caja_dolares_usd = None
    fx_mep = None
    fx_usd = None

    account_re = re.compile(r"Cuenta\s+(.+?)\s+Fecha\s+resumen\s+(\d{2}/\d{2}/\d{4})")
    comitente_re = re.compile(r"N°\s+Comitente\s+(\d+)")
    total_re = re.compile(r"\bTotal\s+(\$|USD)\s*([\d\.,-]+)")
    acciones_line_re = re.compile(r"Acciones\s+(\$|USD)\s*([\d\.,-]+)\s+Pesos\s+\$\s*([\d\.,-]+)")
    bonos_line_re = re.compile(r"Bonos\s+(\$|USD)\s*([\d\.,-]+)\s+D[oó]lares\s+USD\s*([\d\.,-]+)")
    cedears_line_re = re.compile(r"Cedears\s+(\$|USD)\s*([\d\.,-]+)")
    fx_re = re.compile(
        r"Tipo\s+de\s+cambio\s+para\s+esa\s+fecha:\s*MEP\s+\$\s*([\d\.,-]+)\s*\|\s*US\s+Dollar\s+\$\s*([\d\.,-]+)"
    )

    for line in lines:
        if account_name is None:
            m = account_re.search(line)
            if m:
                account_name = m.group(1).strip()
                report_date = to_iso_date(m.group(2))

        if comitente is None:
            m = comitente_re.search(line)
            if m:
                comitente = m.group(1)

        if total_cartera is None:
            m = total_re.search(line)
            if m:
                total_cartera_currency = symbol_to_currency(m.group(1))
                total_cartera = parse_number_ar(m.group(2))

        if total_acciones is None or caja_pesos_ars is None:
            m = acciones_line_re.search(line)
            if m:
                total_acciones_currency = symbol_to_currency(m.group(1))
                total_acciones = parse_number_ar(m.group(2))
                caja_pesos_ars = parse_number_ar(m.group(3))

        if total_bonos is None or caja_dolares_usd is None:
            m = bonos_line_re.search(line)
            if m:
                total_bonos_currency = symbol_to_currency(m.group(1))
                total_bonos = parse_number_ar(m.group(2))
                caja_dolares_usd = parse_number_ar(m.group(3))

        if total_cedears is None:
            m = cedears_line_re.search(line)
            if m:
                total_cedears_currency = symbol_to_currency(m.group(1))
                total_cedears = parse_number_ar(m.group(2))

        if fx_mep is None or fx_usd is None:
            m = fx_re.search(line)
            if m:
                fx_mep = parse_number_ar(m.group(1))
                fx_usd = parse_number_ar(m.group(2))

    required = {
        "account_name": account_name,
        "report_date": report_date,
        "comitente": comitente,
        "total_cartera": total_cartera,
        "total_cartera_currency": total_cartera_currency,
        "total_acciones": total_acciones,
        "total_acciones_currency": total_acciones_currency,
        "total_bonos": total_bonos,
        "total_bonos_currency": total_bonos_currency,
        "total_cedears": total_cedears,
        "total_cedears_currency": total_cedears_currency,
        "caja_pesos_ars": caja_pesos_ars,
        "caja_dolares_usd": caja_dolares_usd,
        "fx_mep_ars_per_usd": fx_mep,
        "fx_us_dollar_ars_per_usd": fx_usd,
    }

    missing = [k for k, v in required.items() if v is None]
    if missing:
        raise ValueError(f"Could not parse summary fields: {', '.join(missing)}")

    return required


def cluster_rows(words: list[dict[str, Any]], tolerance: float = 1.8) -> list[list[dict[str, Any]]]:
    rows: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    row_y = None

    sorted_words = sorted(words, key=lambda w: (w["top"], w["x0"]))
    for w in sorted_words:
        y = w["top"]
        if row_y is None:
            current = [w]
            row_y = y
            continue

        if abs(row_y - y) <= tolerance:
            current.append(w)
        else:
            current.sort(key=lambda x: x["x0"])
            rows.append(current)
            current = [w]
            row_y = y

    if current:
        current.sort(key=lambda x: x["x0"])
        rows.append(current)

    return rows


def parse_positions(pdf: pdfplumber.PDF, summary: dict[str, Any], source_pdf: str) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    n_pages = len(pdf.pages)

    last_page_index = n_pages - 1
    if last_page_index >= 0:
        last_text = pdf.pages[last_page_index].extract_text() or ""
        if "Informaci" not in last_text or "titulares" not in last_text.lower():
            last_page_index = n_pages

    for page_idx in range(1, last_page_index):
        page = pdf.pages[page_idx]
        words = page.extract_words(x_tolerance=1, y_tolerance=2)
        if not words:
            continue

        section_titles = []
        for w in words:
            t = w["text"]
            if t in SECTIONS:
                section_titles.append({"section": t, "top": w["top"]})

        section_titles.sort(key=lambda x: x["top"])
        if not section_titles:
            continue

        for i, st in enumerate(section_titles):
            section = st["section"]
            title_top = st["top"]
            next_top = section_titles[i + 1]["top"] if i + 1 < len(section_titles) else None

            header_candidates = [
                w
                for w in words
                if w["text"] == "Especie" and w["top"] > title_top and w["top"] < title_top + 80
            ]
            if not header_candidates:
                continue

            header_y = min(h["top"] for h in header_candidates)
            y_min = header_y + 8
            y_max = (next_top - 5) if next_top is not None else (page.height - 10)

            body_words = [w for w in words if w["top"] >= y_min and w["top"] <= y_max]
            rows = cluster_rows(body_words, tolerance=1.8)

            for row in rows:
                tokens = [w["text"] for w in row]
                if not tokens:
                    continue

                especie = tokens[0]
                if not re.fullmatch(r"^[A-Z0-9]{2,6}$", especie):
                    continue

                money_idx = [
                    idx
                    for idx, tok in enumerate(tokens)
                    if tok == "$" or tok.lower() in {"u$s", "usd"}
                ]
                if len(money_idx) < 2:
                    continue

                d1 = money_idx[-2]
                d2 = money_idx[-1]
                if d1 - 2 < 1:
                    continue
                if d1 + 1 >= len(tokens) or d2 + 1 >= len(tokens):
                    continue

                qty_str = tokens[d1 - 2]
                garantia_str = tokens[d1 - 1]
                precio_str = tokens[d1 + 1]
                valor_str = tokens[d2 + 1]
                descripcion = " ".join(tokens[1 : d1 - 2]).strip()

                try:
                    cantidad = parse_number_ar(qty_str)
                    garantia = parse_number_ar(garantia_str)
                    precio = parse_number_ar(precio_str)
                    valor_actual = parse_number_ar(valor_str)
                except ValueError:
                    continue

                currency = "ARS" if tokens[d1] == "$" else "USD"

                records.append(
                    {
                        "broker": "balanz",
                        "report_date": summary["report_date"],
                        "comitente": summary["comitente"],
                        "section": section,
                        "especie": especie,
                        "descripcion": descripcion,
                        "cantidad": cantidad,
                        "garantia": garantia,
                        "precio": precio,
                        "valor_actual": valor_actual,
                        "currency": currency,
                        "source_pdf": source_pdf,
                    }
                )

    return records


def main() -> None:
    parser = argparse.ArgumentParser(description="Extract Balanz consolidated positions from PDF")
    parser.add_argument("--input", help="Path to input PDF")
    parser.add_argument("--out-dir", default="out", help="Output directory (default: out)")
    args = parser.parse_args()

    repo_root = Path.cwd()
    input_path = resolve_input_path(args.input, repo_root)
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = repo_root / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    with pdfplumber.open(input_path) as pdf:
        if not pdf.pages:
            raise ValueError("PDF has no pages")

        page0_text = pdf.pages[0].extract_text() or ""
        summary_base = parse_summary(page0_text)
        positions = parse_positions(pdf, summary_base, input_path.name)

    positions_columns = [
        "broker",
        "report_date",
        "comitente",
        "section",
        "especie",
        "descripcion",
        "cantidad",
        "garantia",
        "precio",
        "valor_actual",
        "currency",
        "source_pdf",
    ]
    summary_columns = [
        "broker",
        "report_date",
        "comitente",
        "account_name",
        "total_cartera",
        "total_cartera_currency",
        "total_acciones",
        "total_acciones_currency",
        "total_bonos",
        "total_bonos_currency",
        "total_cedears",
        "total_cedears_currency",
        "caja_pesos_ars",
        "caja_dolares_usd",
        "fx_mep_ars_per_usd",
        "fx_us_dollar_ars_per_usd",
        "source_pdf",
    ]

    positions_df = pd.DataFrame(positions, columns=positions_columns)
    summary_row = {
        "broker": "balanz",
        "report_date": summary_base["report_date"],
        "comitente": summary_base["comitente"],
        "account_name": summary_base["account_name"],
        "total_cartera": summary_base["total_cartera"],
        "total_cartera_currency": summary_base["total_cartera_currency"],
        "total_acciones": summary_base["total_acciones"],
        "total_acciones_currency": summary_base["total_acciones_currency"],
        "total_bonos": summary_base["total_bonos"],
        "total_bonos_currency": summary_base["total_bonos_currency"],
        "total_cedears": summary_base["total_cedears"],
        "total_cedears_currency": summary_base["total_cedears_currency"],
        "caja_pesos_ars": summary_base["caja_pesos_ars"],
        "caja_dolares_usd": summary_base["caja_dolares_usd"],
        "fx_mep_ars_per_usd": summary_base["fx_mep_ars_per_usd"],
        "fx_us_dollar_ars_per_usd": summary_base["fx_us_dollar_ars_per_usd"],
        "source_pdf": input_path.name,
    }
    summary_df = pd.DataFrame([summary_row], columns=summary_columns)

    xlsx_path = out_dir / f"{input_path.stem}.xlsx"
    with pd.ExcelWriter(xlsx_path, engine="openpyxl") as writer:
        positions_df.to_excel(writer, sheet_name="positions", index=False)
        summary_df.to_excel(writer, sheet_name="summary", index=False)

    if not positions_df.empty:
        fx_mep = summary_row["fx_mep_ars_per_usd"]
        total_currency = summary_row["total_cartera_currency"]

        if total_currency == "ARS":
            sum_pos_ars = float(positions_df.loc[positions_df["currency"] == "ARS", "valor_actual"].sum())
            sum_pos_usd = float(positions_df.loc[positions_df["currency"] == "USD", "valor_actual"].sum())
            total_calculado = sum_pos_ars + (sum_pos_usd * fx_mep) + summary_row["caja_pesos_ars"] + (
                summary_row["caja_dolares_usd"] * fx_mep
            )
            diff = total_calculado - summary_row["total_cartera"]
            if abs(diff) > 5:
                print(
                    f"WARNING: reconciliation diff is {diff:.2f} ARS "
                    f"(calculated={total_calculado:.2f}, total_cartera={summary_row['total_cartera']:.2f})"
                )

        elif total_currency == "USD":
            sum_pos_usd = float(positions_df.loc[positions_df["currency"] == "USD", "valor_actual"].sum())
            sum_pos_ars = float(positions_df.loc[positions_df["currency"] == "ARS", "valor_actual"].sum())
            total_calculado = sum_pos_usd + (sum_pos_ars / fx_mep) + summary_row["caja_dolares_usd"] + (
                summary_row["caja_pesos_ars"] / fx_mep
            )
            diff = total_calculado - summary_row["total_cartera"]
            if abs(diff) > 0.05:
                print(
                    f"WARNING: reconciliation diff is {diff:.2f} USD "
                    f"(calculated={total_calculado:.2f}, total_cartera={summary_row['total_cartera']:.2f})"
                )

    print(f"Positions extracted: {len(positions_df)}")
    print(f"Generated: {xlsx_path}")


if __name__ == "__main__":
    main()
