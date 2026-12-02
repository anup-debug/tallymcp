import threading

import pytest

from tallymcp.client import Settings, TallyClient
from tallymcp.server import create_server

from .fake_tally import FakeTally, make_server


@pytest.fixture
def fake():
    fake = FakeTally()
    srv = make_server(fake)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    fake.url = f"http://127.0.0.1:{srv.server_address[1]}"
    yield fake
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def settings(fake):
    return Settings(url=fake.url, allow_writes=True)


@pytest.fixture
def client(settings):
    return TallyClient(settings)


@pytest.fixture
def server(settings):
    return create_server(settings)
