from pathlib import Path
import os
import pytest

@pytest.fixture
def private_fixture():
    def locate(name):
        path = Path(__file__).parent / 'fixtures' / 'private' / name
        if not path.exists():
            if os.environ.get('CARDS_PUBLIC_CI') == '1':
                pytest.skip(f'private fixture {name} is not published')
            pytest.fail(f'missing fixture {name}: see HANDOVER §Setup')
        return path
    return locate


@pytest.fixture(autouse=True)
def _no_update_checks(monkeypatch):
    """Servers started by tests must not ask GitHub for releases or update themselves."""
    monkeypatch.setenv('ANKIPLUSMCP_UPDATES', 'off')


@pytest.fixture(autouse=True)
def _ocr_backend(request, monkeypatch):
    """Most OCR expectations were measured on Tesseract, so tests pin it unless they opt in with
    @pytest.mark.ocria (which leaves the default engine choice in place)."""
    if request.node.get_closest_marker('ocria') is None:
        monkeypatch.setenv('ANKIPLUSMCP_OCR_BACKEND', 'tesseract')


def pytest_configure(config):
    config.addinivalue_line('markers', 'ocria: run with the default (OCRia-nano) OCR engine')
