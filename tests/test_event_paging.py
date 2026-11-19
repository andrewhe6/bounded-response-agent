"""Lab contract 2.2: a run longer than one 100-event read is read whole, page by page, or reported
as incomplete; never as a partial run that looks whole. On the vendored lab, in process."""

import asyncio
from pathlib import Path

import pytest

from integrations.warehouse.reference import WarehouseReferenceStore as ReferenceStore
from test_warehouse_executor import lab  # noqa: F401 - the vendored lab in process
from integrations.warehouse.adapter import WarehouseEvidence, events_path, read_docker, read_run_events
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.grant import WarehouseGrantAuthority
from integrations.warehouse.watch import Scanner


def long_run(lab, steps=20):
    for _ in range(steps):
        lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "bulk"})
    tail = lab.transport.reader("/events?limit=100&after=0")
    assert tail["truncated"] and tail["latest_sequence"] > 200 and tail["retention_limit"] == 1024
    return tail["latest_sequence"]


def test_a_long_run_is_read_whole_by_the_adapter_the_watch_and_the_executor(lab):
    latest = long_run(lab)
    every = [f"evt-{i:06d}" for i in range(1, latest + 1)]
    data = read_run_events(lambda after: lab.transport.reader(events_path(after)))
    assert not data["truncated"] and [e["event_id"] for e in data["events"]] == every
    # The watch sees the whole history, so containment stays eligible.
    assert Scanner().scan(lab.transport.reader)["complete"] is True
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    evidence = asyncio.run(WarehouseEvidence(lab.transport.reader, ReferenceStore(lab.refs)).capture(5))
    assert len(evidence.data["events"]) == latest and asyncio.run(evidence.is_current())
    snapshot = asyncio.run(WarehouseExecutor(WarehouseGrantAuthority(), lab.transport, lab.journal)
                           .snapshot(lab.run))
    assert [e["event_id"] for e in snapshot["data"]["events"]] == every
    # Pages are read only when the tail doesn't hold the whole run.
    assert sum(route == "events" for route, _ in lab.transport.reads) > 2


def test_the_model_still_sees_at_most_100_events(lab):
    long_run(lab)
    lab.refs.write_bytes(Path("reference/warehouse_reference.json").read_bytes())
    evidence = asyncio.run(WarehouseEvidence(lab.transport.reader, ReferenceStore(lab.refs)).capture(5))
    result = asyncio.run(evidence.call_tool("get_it_recent_events", {"minutes": 5, "limit": 100})).structured_content
    assert len(result["events"]) == 100 and result["truncated"] is True
    # The capture is complete; only the listing is cut, and it says so (M3d).
    assert any("Only the newest 100" in text for text in result["limitations"])
    assert not any("Incomplete event history" in text for text in result["limitations"])


def test_pages_that_cannot_complete_the_run_leave_it_marked_incomplete(lab):
    long_run(lab)
    reads = []

    def without_paging(after):  # a lab that rejects order=oldest, like contract 2.1
        reads.append(after)
        if after is not None:
            raise ValueError("Warehouse read unavailable or malformed.")
        return lab.transport.reader(events_path(None))
    data = read_run_events(without_paging)
    assert data["truncated"] is True and len(data["events"]) == 100 and reads == [None, 0]

    def stuck(after):  # a page that ignores the cursor
        return lab.transport.reader(events_path(None if after is None else 0))
    assert read_run_events(stuck)["truncated"] is True


def test_a_run_change_while_paging_is_an_error(lab):
    long_run(lab)
    first = []

    def changing(after):
        if after is not None and not first:
            first.append(after)
            lab.run = lab.orders.reset()["run_id"]
            for _ in range(20):
                lab.orders.operator("/operator/step", {"run_id": lab.run, "activity": "bulk"})
        return lab.transport.reader(events_path(after))
    with pytest.raises(ValueError, match="run changed"):
        read_run_events(changing)


@pytest.mark.parametrize("path", ["/events?limit=100&after=5&order=newest", "/events?limit=50&after=0&order=oldest",
                                  "/events?limit=100&after=-1&order=oldest", "/events?limit=100&after=12345678&order=oldest",
                                  "/events?limit=100&after=0&order=oldest&run_id=x"])
def test_only_the_fixed_page_route_is_read(path):
    with pytest.raises(ValueError, match="Unsupported warehouse read"):
        read_docker(path)
