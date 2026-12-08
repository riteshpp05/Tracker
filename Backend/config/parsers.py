from rest_framework.parsers import BaseParser


class RawBinaryParser(BaseParser):
    """Accepts raw bytes from application/octet-stream, text/csv, or Excel uploads."""

    media_type = "*/*"

    def parse(self, stream, media_type=None, parser_context=None):
        return stream.read()
