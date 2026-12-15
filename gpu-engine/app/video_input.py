"""Bounded structural validation for MP4 driving videos and generated outputs."""
import struct

MAX_VIDEO_BOXES = 10_000


class InvalidInferenceVideo(ValueError):
    """Raised when uploaded bytes are not a structurally valid MP4 container."""


def validate_mp4_video(data: bytes) -> None:
    if not data or len(data) < 24:
        raise InvalidInferenceVideo("Video is empty or too short to be a valid MP4 file.")

    offset = 0
    box_count = 0
    found = set()
    total = len(data)

    while offset < total:
        box_count += 1
        if box_count > MAX_VIDEO_BOXES or total - offset < 8:
            raise InvalidInferenceVideo("MP4 container has an invalid box layout.")

        size32, box_type = struct.unpack_from(">I4s", data, offset)
        header_size = 8
        if size32 == 1:
            if total - offset < 16:
                raise InvalidInferenceVideo("MP4 extended box header is truncated.")
            box_size = struct.unpack_from(">Q", data, offset + 8)[0]
            header_size = 16
        elif size32 == 0:
            box_size = total - offset
        else:
            box_size = size32

        if box_size < header_size or box_size > total - offset:
            raise InvalidInferenceVideo("MP4 box size is invalid or truncated.")

        found.add(box_type)
        offset += box_size

    if offset != total or not {b"ftyp", b"moov", b"mdat"}.issubset(found):
        raise InvalidInferenceVideo("Video must be a complete MP4 containing ftyp, moov and mdat boxes.")
