"""Build the body of a file upload by hand, for tests that break or cut it."""

FORM_BOUNDARY = "grenze"
FORM_CONTENT_TYPE = f"multipart/form-data; boundary={FORM_BOUNDARY}"
FORM_END = f"--{FORM_BOUNDARY}--\r\n".encode()


def build_form_part(
    content: bytes, *, field_name: str = "pages", file_name: str | None = "seite.jpg"
) -> bytes:
    """Build one part of a form.

    Args:
        content: The bytes of the part.
        field_name: The name of the form field.
        file_name: The name that the client gives the file. `None` makes the
            part a text and not a file.

    Returns:
        The part with its boundary line, but without the end of the form.
    """
    disposition = f'form-data; name="{field_name}"'
    if file_name is not None:
        disposition += f'; filename="{file_name}"'
    head = f"--{FORM_BOUNDARY}\r\nContent-Disposition: {disposition}\r\n\r\n"
    return head.encode() + content + b"\r\n"


def build_form(*parts: bytes) -> bytes:
    """Build a complete form.

    Args:
        *parts: The parts from `build_form_part`.

    Returns:
        The body of the request.
    """
    return b"".join(parts) + FORM_END
