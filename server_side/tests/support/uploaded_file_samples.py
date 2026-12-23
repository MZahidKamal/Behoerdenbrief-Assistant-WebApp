"""Small invented files for the tests of the upload checks.

No real letter and no real photo is in the repository: the tests build every
file themselves (SECURITY §8, §16a).
"""

# Only the first bytes are real. That is enough for the check of the type,
# because it looks at nothing else.
JPEG_START = b"\xff\xd8\xff\xe0" + b"invented picture"
PNG_START = b"\x89PNG\r\n\x1a\n" + b"invented picture"
PDF_START = b"%PDF-1.7\n" + b"invented document"


def build_file_type_box(main_brand: bytes, *compatible_brands: bytes) -> bytes:
    """Build the first box of a HEIC, AVIF or video file.

    The box says which kinds of content the file has. Each kind is a "brand"
    of four letters.

    Args:
        main_brand: The brand that the file names first, for example `heic`.
        *compatible_brands: The other brands of the file.

    Returns:
        The box: its size, the word `ftyp`, the main brand, a version number
        and the other brands.
    """
    minor_version = bytes(4)
    box_content = b"ftyp" + main_brand + minor_version + b"".join(compatible_brands)
    return (len(box_content) + 4).to_bytes(4, "big") + box_content


# The brands that an iPhone writes, followed by invented content.
HEIC_START = (
    build_file_type_box(b"heic", b"mif1", b"MiHE", b"MiPr", b"miaf", b"MiHB", b"heic")
    + b"invented picture"
)
