"""
Read the page order of a bibliographic SIP from the representation METS files.

This is a workaround for the SIP.py model not yet having a page order. The
transformator could model each newspaper_issue_page in SIP.py instead, with a
page_number, maybe modelling the total number of pages as well. The creator
could then build the NewspaperPage records from sip.entity.has_part.

This workaround was chosen because of time-constraints during implementation.
If you are reading this, it is a sign you should evaluate if this code should
move to SIP.py so that balance is restored to the universe. 🙏
"""

from pathlib import Path
from urllib.parse import unquote
from xml.etree import ElementTree

import sippy

METS = "{http://www.loc.gov/METS/}"
XLINK_HREF = "{http://www.w3.org/1999/xlink}href"


def get_page_orders(sip: sippy.SIP) -> dict[Path, int]:
    """
    Map the path of each file that is a single page to that page's @ORDER.

    Files that aren't in a page div, such as a PDF of the whole work, are left
    out.
    """
    representation_dirs = {
        # Every file sits in <representation>/data/, next to the METS file.
        Path(file.stored_at.file_path).resolve().parent.parent
        for representation in sip.entity.is_represented_by
        if isinstance(representation, sippy.DigitalRepresentation)
        for file in representation.includes
        if file.stored_at.file_path is not None
    }

    page_orders: dict[Path, int] = {}
    for representation_dir in sorted(representation_dirs):
        page_orders |= get_representation_page_orders(representation_dir)
    return page_orders


def get_representation_page_orders(representation_dir: Path) -> dict[Path, int]:
    mets_path = representation_dir / "METS.xml"
    if not mets_path.is_file():
        raise ValueError(f"Missing representation METS file '{mets_path}'.")
    mets = ElementTree.parse(mets_path).getroot()

    # A file pointer may point to a file group or to a single file.
    hrefs_by_id: dict[str, list[str]] = {}
    for file_grp in mets.iter(f"{METS}fileGrp"):
        hrefs = [
            flocat.get(XLINK_HREF, "")
            for flocat in file_grp.iter(f"{METS}FLocat")
        ]
        if file_grp.get("ID"):
            hrefs_by_id[file_grp.get("ID")] = hrefs
    for file in mets.iter(f"{METS}file"):
        if file.get("ID"):
            hrefs_by_id[file.get("ID")] = [
                flocat.get(XLINK_HREF, "") for flocat in file.iter(f"{METS}FLocat")
            ]

    page_orders: dict[Path, int] = {}
    for div in mets.iter(f"{METS}div"):
        if (div.get("TYPE") or "").lower() != "page":
            continue

        order = div.get("ORDER")
        if order is None or not order.isdigit():
            raise ValueError(
                f"Page div '{div.get('ID')}' in '{mets_path}' needs a numeric @ORDER, "
                f"found {order!r}."
            )

        for fptr in div.iter(f"{METS}fptr"):
            file_id = fptr.get("FILEID", "")
            if file_id not in hrefs_by_id:
                raise ValueError(
                    f"Page div '{div.get('ID')}' in '{mets_path}' points to "
                    f"unknown FILEID '{file_id}'."
                )
            for href in hrefs_by_id[file_id]:
                path = representation_dir / unquote(href)
                page_orders[path.resolve()] = int(order)

    return page_orders
