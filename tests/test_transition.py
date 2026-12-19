import pytest

from core.service import SCHEMA as CORE
from light.storage import initialize
from matsuda.service import SCHEMA as MATSUDA
from mikami.service import SCHEMA as MIKAMI
from runtime_controller.authority import SCHEMA as AUTHORITY
from runtime_controller.service import SCHEMA as RUNTIME
from runtime_controller.services import SCHEMA as SERVICES
from ryuzaki.outbox import ReportOutbox
from watari_common.common import DB
from watari_common.transition import run


@pytest.mark.parametrize("governed", [False, True])
def test_transition(tmp_path, governed):
    root = tmp_path / "old"
    target = tmp_path / "save"
    rt = DB(root / "runtime/runtime.db", RUNTIME + (AUTHORITY if governed else ""))
    DB(root / "core/watari.db", CORE)
    initialize(root / "light/light.db")
    for table in ("pending_reports", "agent_pending_reports"):
        ReportOutbox(root / "ryuzaki/ryuzaki.db", None, table)
    if governed:
        DB(root / "mikami/mikami.db", MIKAMI)
        DB(root / "matsuda/matsuda.db", MATSUDA)
    with rt.tx() as c:
        if governed:
            c.execute("UPDATE light_authority SET state='SUSPENDED',epoch=3")
        c.execute("INSERT INTO instances VALUES('cam','id','ringo',1,'REGISTERED')")
        c.execute("INSERT INTO commands VALUES('c','a','cam','fp','light','quarantine','UNKNOWN',NULL,0)")
        c.execute("INSERT INTO quarantines VALUES('q','cam','id','c',NULL,'[]',0,NULL)")
    with pytest.raises(ValueError, match="commands"):
        run(root, governed, target)
    with rt.tx() as c:
        c.execute("UPDATE commands SET status='SUCCEEDED'")
    counts = run(root, governed, target)
    assert counts["runtime.quarantines"] == 1
    if governed:
        assert counts["authority"] == ("SUSPENDED", 3)
    with pytest.raises(FileExistsError):
        run(root, governed, target)
    DB(rt.path, SERVICES + AUTHORITY)
    assert run(root, governed, target, compare=True) == counts
    with rt.tx() as c:
        c.execute("UPDATE quarantines SET released_at=100")
    with pytest.raises(ValueError, match="runtime.quarantines"):
        run(root, governed, target, compare=True)
