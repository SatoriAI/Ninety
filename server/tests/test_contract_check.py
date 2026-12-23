import runpy
import shutil
from pathlib import Path

import pytest
import yaml

from server.config.settings import REPOSITORY_ROOT


def test_a_schema_that_differs_fails_with_a_diff_and_leaves_the_contract_alone(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # The script reads the contract beside itself, so a copy runs whole against another one.
    script = shutil.copy(REPOSITORY_ROOT / "server" / "contract_check.py", tmp_path)
    schema = yaml.safe_load((REPOSITORY_ROOT / "server" / "openapi.yaml").read_text())
    schema["info"]["title"] = "Another API"
    contract = tmp_path / "openapi.yaml"
    contract.write_text(yaml.safe_dump(schema))
    before = contract.read_bytes()

    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(str(script), run_name="__main__")

    assert stopped.value.code == 1
    printed = capsys.readouterr().out.splitlines()
    assert "-  title: Another API" in printed
    assert "+  title: Ninety API" in printed
    assert contract.read_bytes() == before
