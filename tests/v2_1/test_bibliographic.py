from pathlib import Path
from xml.etree import ElementTree

import pytest

import sippy
from app.v2_1.creator import (
    create_mh_mets_data,
    create_mh_sidecar_data,
    get_jinja_template,
    get_target_mh_entity_record_type,
    write_mediahaven_sip,
)

from app.v2_1.langstrings import get_nl_string
from transformator.v2_1 import transform


examples = Path("tests/sip-examples/2.1")
newspapers = [
    "newspaper_c44a0b0d-6e2f-4af2-9dab-3a9d447288d0",
    "newspaper_tiff_alto_pdf_ebe47259-8f23-4a2d-bf49-55ae1d855393",
]

NS = {
    "mets": "http://www.loc.gov/METS/",
    "mh": "https://zeticon.mediahaven.com/metadata/25.1/mh/",
    "mhs": "https://zeticon.mediahaven.com/metadata/25.1/mhs/",
}
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"


def load_sip(name: str) -> sippy.SIP:
    sip_path = next((examples / name).iterdir())
    return sippy.SIP.deserialize(transform.transform_sip(sip_path))


@pytest.fixture(params=newspapers)
def sip(request) -> sippy.SIP:
    return load_sip(request.param)


def test_sidecar_type_of_resource(sip: sippy.SIP):
    sidecar = create_mh_sidecar_data(sip)

    assert sidecar["Dynamic"]["text_type"] == "Printed"
    assert sidecar["Dynamic"]["type_viaa"] == "paper"


def test_sidecar_rejects_other_types_of_resource(sip: sippy.SIP):
    sip.entity.type = sippy.EntityClass.image

    with pytest.raises(ValueError, match="No MediaHaven text_type"):
        create_mh_sidecar_data(sip)


def test_sidecar_keeps_common_fields(sip: sippy.SIP):
    sidecar = create_mh_sidecar_data(sip)

    assert sidecar["Descriptive"]["mh:Title"]
    assert sidecar["Dynamic"]["dcterms_created"] == sip.entity.date_created.value
    assert sidecar["Dynamic"]["ContentCategory"] == "Textual works – Print"


def test_newspaper_sidecar():
    sidecar = create_mh_sidecar_data(load_sip(newspapers[0]))

    assert sidecar["Descriptive"]["mh:Title"] == "Le Chat Blanc"
    assert sidecar["Dynamic"]["dc_types"] == [
        ("multiselect", "krant"),
        ("multiselect", "amateurkrant"),
    ]
    assert ("Trefwoord", "katten") in sidecar["Dynamic"]["dc_subjects"]
    assert sidecar["Dynamic"]["dcterms_created"] == "XXXX-XX-XX"
    assert sidecar["Dynamic"]["dcterms_issued"] == "2022-08-02"
    assert sidecar["Dynamic"]["dc_rights_licenses"] == [
        ("multiselect", "VIAA-PUBLIEK-METADATA-LTD")
    ]
    assert sidecar["Dynamic"]["dc_coverages"] == [("ruimte", "Gent, België")]
    assert sidecar["Dynamic"]["dc_identifier_localid"] == "CHATBLANC_2022_001"
    assert sidecar["Dynamic"]["dc_identifier_localids"] == [
        ("abraham_id", "c:bnc:99999")
    ]


def test_sidecar_batch_id(sip: sippy.SIP):
    sip.entity.local_identifier.append(
        sippy.LocalIdentifier(
            value="BMXMJPGB01",
            type="https://data.hetarchief.be/ns/object/batch",
        )
    )

    sidecar = create_mh_sidecar_data(sip)

    assert ("batch", "BMXMJPGB01") in sidecar["Dynamic"]["dc_identifier_localids"]


def render_mets(sip: sippy.SIP) -> ElementTree.Element:
    mets_data = create_mh_mets_data(sip, "abcdefghij", "Tape", "25.1")
    return ElementTree.fromstring(get_jinja_template().render(mets_data))


def sidecar_of(mets: ElementTree.Element, dmd_id: str) -> ElementTree.Element:
    return mets.find(f"mets:dmdSec[@ID='{dmd_id}']//mhs:Sidecar", NS)


def media_files(div: ElementTree.Element) -> list[str]:
    """
    The FILEIDs of the Media children of a struct map div.
    """
    return [
        fptr.get("FILEID")
        for media in div.findall("mets:div[@TYPE='Media']", NS)
        for fptr in media.findall("mets:div[@TYPE='Representation']/mets:fptr", NS)
    ]


def file_names(mets: ElementTree.Element, file_ids: list[str]) -> list[str]:
    hrefs = {
        file.get("ID"): file.find("mets:FLocat", NS).get(XLINK_HREF)
        for file in mets.iterfind(".//mets:file", NS)
    }
    return [Path(hrefs[file_id]).name for file_id in file_ids]


def test_newspaper_record_type(sip: sippy.SIP):
    assert get_target_mh_entity_record_type(sip) == "newspaper"


def test_other_bibliographic_types_are_rejected(sip: sippy.SIP):
    sip.entity.type = sippy.EntityClass.image

    with pytest.raises(ValueError, match="No MediaHaven record type"):
        get_target_mh_entity_record_type(sip)


def test_newspaper_struct_map(sip: sippy.SIP):
    mets = render_mets(sip)

    [newspaper] = mets.findall("mets:structMap/mets:div", NS)
    assert newspaper.get("TYPE") == "Newspaper"
    assert newspaper.get("DMDID") == "DMDID-NEWSPAPER"
    assert sidecar_of(mets, "DMDID-NEWSPAPER") is not None

    pages = newspaper.findall("mets:div[@TYPE='NewspaperPage']", NS)
    assert [page.get("ORDER") for page in pages] == ["1", "2", "3"]
    for number, page in enumerate(pages, start=1):
        # one TIFF and one ALTO file per page, in representation order
        assert file_names(mets, media_files(page)) == [
            f"18950101_{number:04d}.tiff",
            f"18950101_{number:04d}.xml",
        ]

        sidecar = sidecar_of(mets, page.get("DMDID"))
        assert sidecar.findtext("mhs:Administrative/mh:ExternalId", namespaces=NS) == (
            f"abcdefghij_{number:04d}"
        )
        assert sidecar.findtext("mhs:Descriptive/mh:Title", namespaces=NS) == (
            f"{get_nl_string(sip.entity.name)} - Pagina {number}"
        )

    # The METS file and anything that isn't a single page hang off the issue.
    issue_files = media_files(newspaper)
    assert issue_files[0] == "FILEID-METS"
    pdfs = [
        file.original_name
        for representation in sip.entity.is_represented_by
        for file in representation.includes
        if file.original_name.endswith(".pdf")
    ]
    assert file_names(mets, issue_files[1:]) == pdfs


def test_newspaper_struct_map_references_every_file_once(sip: sippy.SIP):
    mets = render_mets(sip)

    file_ids = [file.get("ID") for file in mets.iterfind(".//mets:file", NS)]
    fptrs = [fptr.get("FILEID") for fptr in mets.iterfind(".//mets:fptr", NS)]
    assert sorted(fptrs) == sorted(file_ids)

    dmd_ids = {dmd.get("ID") for dmd in mets.iterfind("mets:dmdSec", NS)}
    div_dmd_ids = [div.get("DMDID") for div in mets.iterfind(".//mets:div[@DMDID]", NS)]
    assert sorted(div_dmd_ids) == sorted(dmd_ids)


def test_newspaper_tiffs_are_essence_and_altos_collateral(sip: sippy.SIP):
    mets = render_mets(sip)

    uses = {
        Path(file.find("mets:FLocat", NS).get(XLINK_HREF)).suffix: file.get("USE")
        for file in mets.iterfind(".//mets:file", NS)
    }
    assert uses[".tiff"] == "Tape"
    assert uses[".xml"] == "Disk"


def test_write_newspaper_mediahaven_sip(sip: sippy.SIP, tmp_path: Path):
    config = {
        "aip_folder": tmp_path,
        "mh_sidecar_version": "25.1",
        "storage": {
            "default_archive_location": "Disk",
            "tape_content_partners": "",
            "disk_content_partners": "",
        },
    }

    mh_sip = write_mediahaven_sip(sip, config, "abcdefghij")

    assert mh_sip.entity_record_type == "newspaper"
    assert (mh_sip.path / "representation_0" / "18950101_0001.tiff").is_file()
