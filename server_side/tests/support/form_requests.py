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


def build_strangely_framed_forms(form: bytes) -> dict[str, bytes]:
    """Put bytes around the parts of a good form that no browser sends.

    Another version of the form parser may forgive them. Then these forms show
    that a body is accepted that was refused before.

    Args:
        form: A complete form from `build_form`.

    Returns:
        Each broken form under the name of its test case.
    """
    first_line = f"--{FORM_BOUNDARY}\r\n".encode()
    long_header = b"X-Long: " + b"a" * 100_000 + b"\r\n"
    return {
        "text-before-the-form": b"Hallo\r\n" + form,
        "spaces-after-the-first-boundary": form.replace(
            first_line, first_line[:-2] + b"  \r\n", 1
        ),
        "very-long-part-header": form.replace(first_line, first_line + long_header, 1),
    }
