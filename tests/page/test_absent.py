"""Friday loads where most of its libraries can't be: in a browser (change 1, 25 Dec). What a page has no use for is
stood in for (friday/page/absent.py): there to be named, refused in plain words when it's really called."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# In a Python of its own: here everything is installed, and most of it loaded already.
AS_IN_A_PAGE = """
import sys
from friday.page import absent
for gone in ("numba", "llvmlite"):
    sys.modules[gone] = None  # Friday knows it may be missing (engine/native.py)
absent.install(even_if_there=True)
"""


def in_a_page(code: str) -> str:
    said = subprocess.run([sys.executable, "-c", AS_IN_A_PAGE + code], capture_output=True, text=True, cwd=ROOT)
    assert said.returncode == 0, said.stderr[-3000:]
    return said.stdout.strip()


def test_all_that_answers_the_app_loads_without_them() -> None:
    loaded = in_a_page("""
import friday.commands.all, friday.api.views, friday.server.app, friday.planner.service, friday.page.serve
installed = [m for m, x in sys.modules.items() if "site-packages" in (getattr(x, "__file__", "") or "")]
print("add" in friday.commands.all.REGISTRY, *{m.split(".")[0] for m in installed})
""")
    page = {"annotated_types", "dateutil", "numpy", "pydantic", "pydantic_core", "six", "typing_extensions",
            "typing_inspection", "tzdata"}  # fmt: skip
    first, *installed = loaded.split()
    assert first == "True"
    assert set(installed) - page == set(), "neither in the page (web/get-pyodide.sh) nor stood in for"


def test_what_isnt_here_is_refused_in_plain_words_when_its_called() -> None:
    assert (
        in_a_page("""
import httpx
from google.oauth2.credentials import Credentials
from friday.core.items import FieldError
for call in (lambda: httpx.get("https://example.com"), lambda: httpx.Client(timeout=3), lambda: Credentials("x")):
    try:
        call()
    except FieldError as e:
        print(e)
""").splitlines()
        == ["Friday can't do this in a browser. The Mac and Linux apps can."] * 3
    )


def test_code_written_for_them_still_reads() -> None:
    """Caught errors, annotations, classes built on theirs: all of it is read as the file loads, none of it called."""
    assert (
        in_a_page("""
import httpx, fastapi
from googleapiclient.errors import HttpError
try:
    raise KeyError("mine")
except (httpx.HTTPError, httpx.TimeoutException, HttpError):
    print("theirs")
except KeyError:
    print("mine")
def reads(a: httpx.Client | None, b: "fastapi.Request") -> list[httpx.Response]: ...
class Mine(fastapi.staticfiles.StaticFiles):
    kept = 3
print(Mine.kept, issubclass(HttpError, Exception), HttpError is httpx.HTTPError)
""")
        == "mine\n3 True False"
    )


def test_one_thats_there_is_itself() -> None:
    """A page can carry some of them (reading an .ics file, a code to scan): then nothing stands in for those."""
    assert (
        in_a_page("""
sys.meta_path[:] = [f for f in sys.meta_path if not isinstance(f, absent.StandIns)]
absent.install()
import icalendar
import scipy
print(type(icalendar).__name__, type(scipy).__name__)
""")
        == "module module"
    )


def test_a_library_friday_begins_to_use_is_thought_of_here() -> None:
    """Each one Friday is installed with is either in the page (web/get-pyodide.sh, or packed with Friday's own code), or
    stood in for, or numba."""
    import tomllib

    named = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["dependencies"]
    from friday.page.absent import NOT_HERE

    page = "".join((ROOT / "web" / f).read_text() for f in ("get-pyodide.sh", "scripts/pack-friday.py"))
    names = {n.split(">")[0].split("=")[0].strip() for n in named}
    modules = {"google-auth-oauthlib": "google_auth_oauthlib", "google-api-python-client": "googleapiclient",
               "tomli-w": "tomli_w"}  # fmt: skip
    missing = {n for n in names if n not in page and modules.get(n, n) not in NOT_HERE}
    assert missing == {"numba"}
