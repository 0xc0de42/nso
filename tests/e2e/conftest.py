from collections.abc import Iterator
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from .processes import Demo


@pytest.fixture
def demo(tmp_path: Path) -> Iterator[Demo]:
    with TemporaryDirectory(dir=tmp_path) as directory, ExitStack() as stack:
        scenario = Demo(Path(directory), stack)
        yield scenario
        scenario.finish()
