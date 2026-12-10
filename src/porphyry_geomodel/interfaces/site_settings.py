"""Settings of the static site (``pgm site``)."""

from pathlib import Path

from pydantic import BaseModel, ConfigDict


class SiteSettings(BaseModel):
    """Where the site is written and the public links it carries (no personal contact data)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    out_dir: Path = Path("site")
    docs_dir: Path = Path("docs")
    figures_dir: Path = Path("docs/figures")
    repo_url: str = "https://github.com/romijulianto/porphyry-geomodel"
    site_url: str = "https://romijulianto.github.io/porphyry-geomodel/"
    author: str = "Romi Julianto"
    github_url: str = "https://github.com/romijulianto"
    linkedin_url: str = "https://www.linkedin.com/in/romijulianto"
