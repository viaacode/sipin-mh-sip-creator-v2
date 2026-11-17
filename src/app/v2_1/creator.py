from datetime import datetime
from pathlib import Path
from typing import Literal
from typing import Any
import shutil

from jinja2 import Environment, FileSystemLoader

import sippy

from app.mediahaven_sip import MediahavenSip
from app.profile_url import parse_profile_url
from app.v2_1.langstrings import get_nl_string

from . import profiles
from .pages import get_page_orders


def get_target_mh_entity_record_type(sip: sippy.SIP) -> str:
    """
    Mapping of the SIP profile to the mediahaven classification and record type
    """
    if sip.entity.type == sippy.EntityClass.video:
        return "basic"
    profile, _ = parse_profile_url(sip)
    if profile == "bibliographic":
        return get_bibliographic_record_type(sip)
    return profile


def get_bibliographic_record_type(sip: sippy.SIP) -> str:
    """
    Mapping between the class of the IE and the MediaHaven record type.
    """
    if sip.entity.type == sippy.EntityClass.newspaper_edition:
        return "newspaper"
    raise ValueError(
        f"No MediaHaven record type for a bibliographic SIP of type '{sip.entity.type}'"
    )


def create_mh_sidecar_data(sip: sippy.SIP) -> dict:
    profile, version = parse_profile_url(sip)

    match profile:
        case "material-artwork":
            profile_module = profiles.material_artwork
        case "film":
            profile_module = profiles.film
        case "basic":
            profile_module = profiles.basic
        case "bibliographic":
            profile_module = profiles.bibliographic
        case _:
            raise ValueError(f"Unsupported profile '{profile}' for version '{version}'")

    return profile_module.get_mh_mapping(sip)


def get_jinja_template():
    """
    Gets the `templates/base.jinja` within the current package.
    """
    templates_path = Path(__file__).parent / "templates"
    env = Environment(
        loader=FileSystemLoader(templates_path),
        autoescape=True,
    )
    return env.get_template("base.jinja")


def create_mh_mets_data(
    sip: sippy.SIP,
    pid: str,
    essence_archive_location: Literal["Disk", "Tape"],
    mh_sidecar_version: str,
) -> dict[str, Any]:
    """
    Create the data needed to render a METS XML file.
    """

    # File IDs, collateral rules and the sidecar mapping follow the SIP profile;
    # the IE's DMD section and struct map follow the MediaHaven record type.
    sip_profile, _ = parse_profile_url(sip)
    entity_record_type = get_target_mh_entity_record_type(sip)

    # A newspaper's files are grouped per page
    page_orders = get_page_orders(sip) if entity_record_type == "newspaper" else {}

    files = []

    digital_representations = [
        r
        for r in sip.entity.is_represented_by
        if isinstance(r, sippy.DigitalRepresentation)
    ]
    for rep_idx, representation in enumerate(digital_representations):
        for file_idx, file in enumerate(representation.includes):
            if file.stored_at.file_path is None:
                raise ValueError(
                    "The file path on SIP.py File must be present in order to create a MediaHaven SIP."
                )

            if file.fixity is None:
                raise ValueError(
                    "The fixity on SIP.py File must be present in order to create a MediaHaven SIP."
                )

            file_path = Path(file.stored_at.file_path)
            file_name = file_path.name

            archive_location = (
                "Disk" if is_collateral(sip_profile, file) else essence_archive_location
            )

            files.append(
                {
                    #
                    # file section
                    "id": f"FILEID-{sip_profile.upper()}-REPRESENTATION-{rep_idx}-{file_idx}",
                    "original_name": file_name,
                    "checksum": file.fixity.value,
                    "archive_location": archive_location,
                    "source_href": file_path,
                    "href": f"representation_{rep_idx}/{file_name}",
                    #
                    # file DMD section
                    "dmd_id": f"DMDID-{sip_profile.upper()}-REPRESENTATION-{rep_idx}-{file_idx}",
                    "external_id": f"{pid}_{rep_idx}_{file_idx}",
                    "pid": pid,
                    "cp_id": sip.entity.maintainer.identifier,
                    "sp_name": "sipin",
                    #
                    # struct map
                    "page": page_orders.get(file_path.resolve()),
                }
            )

    dc_title = get_nl_string(sip.entity.name)
    pages = get_pages(files, pid, dc_title)

    sidecar = create_mh_sidecar_data(sip)

    events = [transform_event(event) for event in sip.events]

    return {
        "mh_sidecar_version": mh_sidecar_version,
        "createdate": datetime.now().isoformat(),
        "entity_record_type": entity_record_type,
        "pid": pid,
        "files": files,
        "pages": pages,
        "ie": sip.entity,
        "dc_title": dc_title,
        "cp": get_nl_string(sip.entity.maintainer.pref_label),
        "cp_id": sip.entity.maintainer.identifier,
        "sp_name": "sipin",
        "sp_id": get_service_provider_id(sip),
        "events": events,
        "amdid": " ".join(event["mets_id"] for event in events),
        "mets_archive_location": essence_archive_location,
        "sidecar": sidecar,
    }


def get_pages(files: list[dict[str, Any]], pid: str, title: str) -> list[dict]:
    """
    The NewspaperPage records, in page order, each with the files of that page.
    A page's external ID is the PID concatenated with the page number.
    """
    orders = sorted({file["page"] for file in files if file["page"] is not None})
    return [
        {
            "order": order,
            "dmd_id": f"DMDID-NEWSPAPER-PAGE-{order}",
            "external_id": f"{pid}_{order:04d}",
            "title": f"{title} - Pagina {order}",
            "files": [file for file in files if file["page"] == order],
        }
        for order in orders
    ]


def is_collateral(profile: str, file: sippy.File) -> bool:
    # altought this field is optional in the KG datamodels (and sippy),
    # the sipin transformator always copies this value over from the SIP
    if file.original_name is None:
        return False

    # file original name contains the file extension, as per the SIP spec
    ext = Path(file.original_name).suffix

    is_film_collateral = profile == "film" and ext.lower() in (".jpg", ".jpeg", ".pdf")
    is_basic_collateral = profile == "basic" and ext.lower() in (".srt",)
    is_any_collateral = ext.lower() in (".xml",)

    return is_film_collateral or is_basic_collateral or is_any_collateral


def write_mediahaven_sip(
    sip: sippy.SIP, config: dict[str, Any], pid: str
) -> MediahavenSip:
    """
    Write the MediaHaven SIP as a folder: the METS file plus a copy of every file.
    """
    mh_sidecar_version = config["mh_sidecar_version"]
    aip_folder = config["aip_folder"]
    essence_archive_location = determine_archive_location(sip, config)
    mets_data = create_mh_mets_data(
        sip, pid, essence_archive_location, mh_sidecar_version
    )

    template = get_jinja_template()
    mets_xml = template.render(mets_data)
    mh_sip_path = Path(aip_folder) / pid

    mh_sip_path.mkdir(parents=True, exist_ok=True)
    mets_file_path = mh_sip_path / "mets.xml"
    with open(mets_file_path, "w") as mets_file:
        mets_file.write(mets_xml)

    for file in mets_data["files"]:
        dest_href = mh_sip_path / Path(file["href"])
        dest_href.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file["source_href"], dest_href)

    return MediahavenSip(
        path=mh_sip_path,
        mets_xml=mets_xml,
        entity_record_type=mets_data["entity_record_type"],
    )


def determine_archive_location(
    sip: sippy.SIP, config: dict[str, Any]
) -> Literal["Disk", "Tape"]:
    """
    Determines the archive location for the SIP based on its maintainer.
    """
    cp_id = sip.entity.maintainer.identifier

    tape_content_partners = [
        or_id.strip().lower()
        for or_id in config["storage"]["tape_content_partners"].split(",")
    ]
    disk_content_partners = [
        or_id.strip().lower()
        for or_id in config["storage"]["disk_content_partners"].split(",")
    ]

    if cp_id.lower() in tape_content_partners:
        return "Tape"
    elif cp_id.lower() in disk_content_partners:
        return "Disk"

    archive_location = config["storage"]["default_archive_location"]
    return archive_location


def transform_event(event: sippy.Event) -> dict[str, Any]:
    return {
        "mets_id": "PREMIS-ID-" + event.id.split("/")[-1],
        "identifier": {
            "type": "UUID",
            "value": event.id.split("/")[-1],
        },
        "type": event.type.split("/")[-1],
        "datetime": event.started_at_time.value,
        "detail": event.note,
        "outcome": map_event_outcome(event.outcome),
        "outcome_note": event.outcome_note,
        "agents": get_event_agents(event),
        "objects": get_event_objects(event),
    }


def map_event_outcome(outcome: sippy.URIRef[sippy.EventOutcome] | None) -> str | None:
    if outcome is None:
        return None
    match outcome.id:
        case "http://id.loc.gov/vocabulary/preservation/eventOutcome/suc":
            return "success"
        case "http://id.loc.gov/vocabulary/preservation/eventOutcome/war":
            return "warning"
        case "http://id.loc.gov/vocabulary/preservation/eventOutcome/fai":
            return "fail"


def get_event_agents(event: sippy.Event) -> list[dict[str, str]]:
    implementer_agent = [
        {
            "type": "Implementer name",
            "value": get_nl_string(event.implemented_by.name),
            "role": "implementer",
        }
    ]
    executing_agent = (
        [
            {
                "type": "Executing program name",
                "value": get_nl_string(event.executed_by.name),
                "role": "executing program",
            }
        ]
        if event.executed_by
        else []
    )
    instrument_agents = [
        {
            "type": "Instrument name",
            "value": get_nl_string(instrument.name),
            "role": "instrument",
        }
        for instrument in event.instrument
    ]
    associated_agents = [
        {
            "type": "Agent name",
            "value": get_nl_string(associated_with.name),
            "role": "associated",
        }
        for associated_with in event.was_associated_with
    ]

    return implementer_agent + executing_agent + instrument_agents + associated_agents


def get_event_objects(event: sippy.Event) -> list[dict[str, str]]:
    results = [
        {
            "type": "UUID",
            "value": result.id,
            "role": "outcome",
        }
        for result in event.result
    ]
    sources = [
        {
            "type": "UUID",
            "value": source.id,
            "role": "source",
        }
        for source in event.source
    ]

    total = results + sources
    if len(total) == 0:
        return [
            {
                "type": "UUID",
                "value": "MH required at least one linking object on events",
                "role": "placeholder",
            }
        ]

    return total


def get_service_provider_id(sip: sippy.SIP) -> str:
    sp_agent = next(
        agent
        for agent in sip.mets_agents
        if agent.type == "ORGANIZATION" and agent.role == "CREATOR"
    )

    if not isinstance(sp_agent.note, dict):
        raise Exception(
            "The note on the METS creator (service provider) should be of type EARKNote."
        )

    note = sippy.EARKNote(**sp_agent.note)
    return note.value
