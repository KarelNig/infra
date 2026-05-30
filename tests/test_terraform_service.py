import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.services.terraform_service import TerraformService


def _make_proc(returncode: int, stdout: bytes, stderr: bytes) -> MagicMock:
    """Build a fake asyncio.subprocess.Process."""
    proc = MagicMock()
    proc.returncode = returncode
    proc.communicate = AsyncMock(return_value=(stdout, stderr))
    return proc


@pytest.fixture
def service() -> TerraformService:
    return TerraformService()


# ---------------------------------------------------------------------------
# _run — happy path
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_run_success(service):
    proc = _make_proc(0, b"Terraform initialized.\n", b"")
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)) as mock_exec:
        code, out, err, simulated = await service._run("init")

    mock_exec.assert_awaited_once()
    assert code == 0
    assert out == "Terraform initialized.\n"
    assert err == ""
    assert simulated is False


@pytest.mark.asyncio
async def test_run_nonzero_returncode(service):
    proc = _make_proc(1, b"", b"Error: something went wrong")
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)):
        code, out, err, simulated = await service._run("apply", "-auto-approve")

    assert code == 1
    assert err == "Error: something went wrong"
    assert simulated is False


# ---------------------------------------------------------------------------
# _run — error paths (simulated fallback)
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_run_file_not_found_simulates(service):
    with patch("asyncio.create_subprocess_exec", side_effect=FileNotFoundError):
        code, out, err, simulated = await service._run("init")

    assert code == 0
    assert "[SIMULATED]" in out
    assert simulated is True


@pytest.mark.asyncio
async def test_run_generic_exception_simulates(service):
    with patch("asyncio.create_subprocess_exec", side_effect=RuntimeError("boom")):
        code, out, err, simulated = await service._run("init")

    assert code == 0
    assert "[SIMULATED]" in out
    assert "boom" in out
    assert simulated is True


# ---------------------------------------------------------------------------
# init()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_init_success(service):
    proc = _make_proc(0, b"Init complete.", b"")
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)):
        result = await service.init()

    assert result["returncode"] == "0"
    assert result["stdout"] == "Init complete."
    assert result["stderr"] == ""
    assert result["simulated"] == "False"


@pytest.mark.asyncio
async def test_init_passes_correct_args(service):
    proc = _make_proc(0, b"", b"")
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)) as mock_exec:
        await service.init()

    args = mock_exec.call_args.args
    assert args[0] == "terraform"
    assert args[1] == "init"


@pytest.mark.asyncio
async def test_init_simulated_when_terraform_missing(service):
    with patch("asyncio.create_subprocess_exec", side_effect=FileNotFoundError):
        result = await service.init()

    assert result["simulated"] == "True"
    assert "[SIMULATED]" in result["stdout"]


# ---------------------------------------------------------------------------
# apply()
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_apply_success(service):
    proc = _make_proc(0, b"Apply complete!", b"")
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)):
        result = await service.apply()

    assert result["returncode"] == "0"
    assert result["stdout"] == "Apply complete!"
    assert result["simulated"] == "False"


@pytest.mark.asyncio
async def test_apply_passes_auto_approve(service):
    proc = _make_proc(0, b"", b"")
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)) as mock_exec:
        await service.apply()

    args = mock_exec.call_args.args
    assert args[0] == "terraform"
    assert args[1] == "apply"
    assert args[2] == "-auto-approve"


@pytest.mark.asyncio
async def test_apply_failure_returncode(service):
    proc = _make_proc(2, b"", b"Plan failed.")
    with patch("asyncio.create_subprocess_exec", new=AsyncMock(return_value=proc)):
        result = await service.apply()

    assert result["returncode"] == "2"
    assert result["stderr"] == "Plan failed."
    assert result["simulated"] == "False"


@pytest.mark.asyncio
async def test_apply_simulated_on_exception(service):
    with patch("asyncio.create_subprocess_exec", side_effect=RuntimeError("no terraform")):
        result = await service.apply()

    assert result["simulated"] == "True"
    assert "no terraform" in result["stdout"]
