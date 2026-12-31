import os
from dataclasses import dataclass
from pathlib import Path

ENV_FILE = Path(__file__).parents[3] / ".env"


@dataclass(frozen=True)
class Settings:
    produck_key: str = ""
    llm_url: str = ""
    llm_key: str = ""
    llm_model: str = ""

    @property
    def missing(self) -> list[str]:
        names = {
            "PRODUCK_API_KEY": self.produck_key,
            "LLM_BASE_URL": self.llm_url,
            "LLM_API_KEY": self.llm_key,
            "LLM_MODEL": self.llm_model,
        }
        return [name for name, value in names.items() if not value]


def load(env_file: Path = ENV_FILE) -> Settings:
    """Real environment variables win over the .env file."""
    values: dict[str, str] = {}
    if env_file.exists():
        for line in env_file.read_text("utf-8-sig").splitlines():
            name, found, value = line.partition("=")
            if found and not name.lstrip().startswith("#"):
                values[name.strip()] = value.strip().strip("\"'")
    values.update({k: v for k, v in os.environ.items() if v})
    return Settings(
        produck_key=values.get("PRODUCK_API_KEY", ""),
        llm_url=values.get("LLM_BASE_URL", "").rstrip("/"),
        llm_key=values.get("LLM_API_KEY", ""),
        llm_model=values.get("LLM_MODEL", ""),
    )
