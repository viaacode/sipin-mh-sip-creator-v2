from pathlib import Path

from app.v2_1.pages import get_representation_page_orders


REPRESENTATION_METS = """<?xml version="1.0" encoding="UTF-8"?>
<mets xmlns="http://www.loc.gov/METS/" xmlns:xlink="http://www.w3.org/1999/xlink">
  <fileSec>
    <fileGrp USE="data" ID="grp-1">
      <file ID="file-1">
        <FLocat LOCTYPE="URL" xlink:type="simple" xlink:href="{href}" />
      </file>
    </fileGrp>
  </fileSec>
  <structMap TYPE="PHYSICAL" LABEL="CSIP">
    <div LABEL="representation_1">
      <div LABEL="data">
        <div TYPE="page" ORDER="1">
          <fptr FILEID="grp-1" />
        </div>
      </div>
    </div>
  </structMap>
</mets>
"""


def test_page_href_is_url_decoded(tmp_path: Path):
    (tmp_path / "METS.xml").write_text(
        REPRESENTATION_METS.format(href="./data/page%20one.tiff")
    )

    page_orders = get_representation_page_orders(tmp_path)

    assert page_orders == {(tmp_path / "data" / "page one.tiff").resolve(): 1}
