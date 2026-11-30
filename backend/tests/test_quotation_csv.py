"""Parsing of the OMI CSVs (backend/scripts/import_omi_quotations.py), without a database.

The archive is the only source of the data: a row lost to its padding is lost
to every user, so padded values must be stripped, never dropped.
"""

from __future__ import annotations

from scripts.import_omi_quotations import import_zone_descriptions, prepare_quotations
from tests.omi_fixtures import SEMESTER

VALORI_HEADER = ("Prov;LinkZona;Cod_Tip;Descr_Tipologia;Stato;Stato_prev;Compr_min;Compr_max;Sup_NL_compr;"
                 "Loc_min;Loc_max;Sup_NL_loc;")
ZONE_HEADER = "Prov;Comune_ISTAT;Comune_amm;Comune_descrizione;Fascia;Zona;Zona_Descr;LinkZona;"


def test_padded_quotation_values_are_stripped_and_their_rows_kept(tmp_path):
    csv = tmp_path / "QI_20242_VALORI.csv"
    csv.write_text("\n".join([
        "Valori OMI semestre 2024/2",
        VALORI_HEADER,
        "MI;MI00000001;20;Abitazioni civili;NORMALE;P;2100;2800;L;7,1;10;L;",
        " MI ; MI00000002 ; 20 ; Abitazioni civili ; OTTIMO ; P ; 1500,5 ; 1900 ; L ; 5 ; 6,25 ; N ;",
    ]) + "\n")
    text, count = prepare_quotations(str(csv), SEMESTER)
    assert count == 2
    rows = [line.split("\t") for line in text.splitlines()]
    assert rows[0] == ["MI00000001", SEMESTER, "20", "Abitazioni civili", "NORMALE", "t", "2100.0", "2800",
                       "L", "7.1", "10.0", "L"]
    assert rows[1] == ["MI00000002", SEMESTER, "20", "Abitazioni civili", "OTTIMO", "t", "1500.5", "1900",
                       "L", "5.0", "6.25", "N"]


def test_padded_zone_values_are_stripped(tmp_path):
    csv = tmp_path / "QI_20242_ZONE.csv"
    csv.write_text("\n".join([
        "Zone OMI semestre 2024/2",
        ZONE_HEADER,
        " MI ; 015146 ; F205 ; MILANO ; B ; B01 ; 'CENTRO STORICO' ; MI00000001 ;",
    ]) + "\n")
    assert import_zone_descriptions(str(csv), SEMESTER) == {("F205", "B01"): {
        "link_zona": "MI00000001", "province_code": "MI", "municipality_istat": "015146",
        "municipality_name": "MILANO", "fascia": "B", "zone_code": "B01", "zone_description": "CENTRO STORICO"}}
