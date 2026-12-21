from functools import cache

from xsdata.formats.dataclass.parsers import DictDecoder
from xsdata.formats.dataclass.parsers.config import ParserConfig


@cache
def get_dict_decoder(
    *,
    fail_on_unknown_properties: bool = True,
    fail_on_unknown_attributes: bool = True,
    decoder_cls: type[DictDecoder] = DictDecoder,
) -> DictDecoder:
    """Return a cached xsdata DictDecoder so dataclass metadata reflection is reused
    across calls.
    """
    return decoder_cls(
        config=ParserConfig(
            fail_on_unknown_properties=fail_on_unknown_properties,
            fail_on_unknown_attributes=fail_on_unknown_attributes,
        ),
    )
