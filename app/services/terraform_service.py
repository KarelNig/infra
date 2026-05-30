import asyncio
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_TERRAFORM_DIR = Path(__file__).resolve().parents[2] / "terraform"


class TerraformService:
    async def _run(self, *args: str) -> tuple[int, str, str, bool]:
        """Returns (returncode, stdout, stderr, simulated)."""
        try:
            proc = await asyncio.create_subprocess_exec(
                "terraform",
                *args,
                cwd=_TERRAFORM_DIR,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await proc.communicate()
            return proc.returncode, stdout.decode(), stderr.decode(), False
        except FileNotFoundError:
            logger.warning("terraform CLI not found — operation simulated")
            return 0, "[SIMULATED] terraform not installed", "", True
        except Exception as exc:
            logger.warning("terraform execution failed (%s) — operation simulated", exc)
            return 0, f"[SIMULATED] {exc}", "", True

    async def init(self) -> dict[str, str]:
        code, out, err, simulated = await self._run("init")
        return {"returncode": str(code), "stdout": out, "stderr": err, "simulated": str(simulated)}

    async def apply(self) -> dict[str, str]:
        code, out, err, simulated = await self._run("apply", "-auto-approve")
        return {"returncode": str(code), "stdout": out, "stderr": err, "simulated": str(simulated)}
