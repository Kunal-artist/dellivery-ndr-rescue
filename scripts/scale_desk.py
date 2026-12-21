"""Isolated Playwright fixture with 40 pages of simulator events."""

import os
from pathlib import Path

import uvicorn

from app.demo import shipment
from app.main import create_app, data_key
from app.simulator import Simulator
from app.store import Store
from app.tms import Tms
from app.workflow import Workflow


def run():
    home = Path(os.environ["RESCUE_HOME"])
    if home.parent != Path(".local") or not home.name.startswith("e2e-"):
        raise RuntimeError("Use the Playwright scale configuration.")
    home.mkdir(exist_ok=False, parents=True)
    os.environ.update(TMS_API_KEY="", GEMINI_API_KEY="", OPS_TOKEN="", ENABLE_EVAL="false")
    sim = Simulator([shipment(i) for i in range(2000)])
    store = Store(home / "demo.sqlite", data_key(home))
    transport = Tms("https://simulator.test", sim.transport, limit=None)
    # Keep WAL open during the import to avoid a checkpoint on every short write.
    with store.connect():
        Workflow(store, transport).poll("local-demo")
    uvicorn.run(
        create_app(),
        host="127.0.0.1",
        port=8096,
        access_log=False,
        timeout_keep_alive=1,
        timeout_graceful_shutdown=5,
    )


if __name__ == "__main__":
    run()
