"""The Allure story of a test as a decorator with types (MEMORY D-178).

The decorator of Allure has no types, so mypy would not check the test under it.
"""

from collections.abc import Callable

import allure


def story[TestFunction: Callable[..., object]](
    story_name: str,
) -> Callable[[TestFunction], TestFunction]:
    """Give a test its Allure story.

    Args:
        story_name: The section of the documents that the test proves.

    Returns:
        The decorator. It does not change the test.
    """
    decorator: Callable[[TestFunction], TestFunction] = allure.story(story_name)
    return decorator
