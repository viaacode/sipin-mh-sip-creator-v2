from typing import Any

import sippy

from . import common
from . import helpers


# the MediaHaven text_type and type_viaa for each entity type
TYPES_OF_RESOURCE: dict[sippy.EntityClass, dict[str, str]] = {
    sippy.EntityClass.newspaper_edition: {
        "text_type": "Printed",
        "type_viaa": "paper",
    },
}


def get_mh_mapping(sip: sippy.SIP) -> dict[str, Any]:
    common_fields = common.get_mh_mapping(sip)
    bibliographic_fields = {
        "Dynamic": get_type_of_resource_fields(sip.entity),
    }

    return helpers.deepmerge(bibliographic_fields, common_fields)


def get_type_of_resource_fields(entity: sippy.IntellectualEntity) -> dict[str, str]:
    if entity.type not in TYPES_OF_RESOURCE:
        raise ValueError(
            f"No MediaHaven text_type and type_viaa for a bibliographic SIP of type '{entity.type}'"
        )
    return TYPES_OF_RESOURCE[entity.type]
